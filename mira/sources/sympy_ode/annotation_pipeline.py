import logging
import os
import re
import time
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Dict, List, Optional

import pystow
import requests
from lxml import etree

from mira.dkg.api import RelationQuery
from mira.dkg.web_client import get_relations_web
from mira.metamodel import TemplateModel
from mira.metamodel.template_model import Annotations, Author
from mira.sources.sympy_ode.agent_pipeline import PhaseResult
from mira.sources.sympy_ode.annotation_constants import (
    # URLs
    DEFAULT_DKG_URL, EUTILS_URL, GEONAMES_URL, MESH_URL, PUBTATOR_URL,
    # MeSH
    ANIMAL_MESH, GENERIC_DISEASES, HUMANS_MESH, MESH_ORGANISM_TAXID,
    PATH_TREES,
    # NCBI Taxonomy
    HOST_ROOTS, PATHOGEN_ROOTS,
    # PubTator corrections and disease text rules
    DISEASE_TEXT_RULES, MPOX_RULE, PUBTATOR_DISEASE_FIX, PUBTATOR_SPECIES_FIX,
    DiseaseRule,
    # Places
    MIN_CITY_POPULATION, PLACE_KIND_RANK, PLACE_SUFFIX, PLACE_SYNONYMS,
    REGIONS,
)

logger = logging.getLogger(__name__)

FIELDS = ("diseases", "pathogens", "hosts", "locations")


@dataclass
class AnnotationResult(PhaseResult):
    """Result of the annotation pipeline.

    Attributes
    ----------
    pmid :
        The PubMed ID that was annotated.
    record :
        The PubMed record: title, abstract, authors, mesh, supplementary.
    terms :
        Kept terms per field: ``{curie: {label, sources, mesh_uis}}``.
    subsumed :
        Dropped terms per field, each with ``subsumed_by``.
    annotations :
        The annotations written to the TemplateModel.
    """
    pmid: Optional[str] = None
    record: Optional[Dict] = None
    terms: Dict[str, Dict] = field(default_factory=lambda: {f: {}
                                                            for f in FIELDS})
    subsumed: Dict[str, Dict] = field(default_factory=lambda: {f: {}
                                                               for f in FIELDS})
    annotations: Optional[Annotations] = None

    @property
    def medline_indexed(self) -> bool:
        return bool(self.record and self.record["mesh"])

    @property
    def provenance(self) -> Dict[str, Dict]:
        """Label and sources of every term, kept or dropped, in the shape of
        MIRA-DB's ``text_annotations.term_provenance``."""
        def entry(t):
            e = {"label": t["label"], "sources": sorted(t["sources"])}
            if "subsumed_by" in t:
                e["subsumed_by"] = sorted(t["subsumed_by"])
            return e
        return {f: {c: entry(t) for c, t in {**self.terms[f],
                                             **self.subsumed[f]}.items()}
                for f in FIELDS}

    def add(self, f, curie, source, label=None, mesh_ui=None):
        if curie:
            t = self.terms[f].setdefault(curie, {"label": label,
                                                 "sources": set(),
                                                 "mesh_uis": set()})
            t["sources"].add(source)
            if mesh_ui:
                t["mesh_uis"].add(mesh_ui)


# ---- Web lookups
def ncbi(endpoint: str, attempts: int = 4, **params) -> requests.Response:
    """Call an NCBI E-utility, waiting between calls and retrying."""
    params.update(tool="mira")
    if os.environ.get("NCBI_API_KEY"):
        params["api_key"] = os.environ["NCBI_API_KEY"]
    for attempt in range(attempts):
        time.sleep(0.35)  # NCBI allows 3 requests without a key
        try:
            r = requests.post(EUTILS_URL + endpoint, data=params, timeout=60)
            if r.ok:
                return r
        except requests.RequestException as e:
            logger.info(f"  NCBI {endpoint} attempt {attempt + 1}: {e}")
        time.sleep(2 * (attempt + 1))
    raise requests.ConnectionError(f"NCBI {endpoint} failed")


def dkg_url(url: Optional[str] = None) -> str:
    return (url or os.environ.get("MIRA_REST_URL")
            or pystow.get_config("mira", "rest_url") or DEFAULT_DKG_URL)


def pick_disease(mesh_ui: str, url: str) -> str:
    """Return the DOID (else MONDO/EFO, else MeSH) term for a MeSH disease."""
    try:
        return _pick_disease(mesh_ui, url)
    except Exception as e:
        logger.info(f"  DKG xref lookup failed for {mesh_ui}: {e}")
        return f"mesh:{mesh_ui}"


@lru_cache(maxsize=None)  # failures can rise, so they are not cached
def _pick_disease(mesh_ui: str, url: str) -> str:
    query = RelationQuery(target_curie=f"mesh:{mesh_ui}", relations="xref",
                          limit=50)
    xrefs = sorted({r.subject for r in get_relations_web(query, url) or []})
    for prefix in ("doid:", "mondo:", "efo:"):
        match = [x for x in xrefs if x.startswith(prefix)]
        if match:
            return match[0]
    return f"mesh:{mesh_ui}"


def taxid_by_name(name: str) -> Optional[str]:
    """Return the NCBI taxid for an organism name, or None if NCBI has no
    match or cannot be reached (the organism is then skipped)."""
    try:
        return _search_taxid(name)
    except Exception as e:
        logger.info(f"  Taxonomy lookup failed for {name!r}, skipping: {e}")
        return None


@lru_cache(maxsize=None)  # failures can rise, so they are not cached
def _search_taxid(name: str) -> Optional[str]:
    """Use exact scientific-name matches only (MeSH "Coronavirus" is a
    synonym of Alphacoronavirus), preferring standard ranks over sub-ranks."""
    if name in MESH_ORGANISM_TAXID:
        return MESH_ORGANISM_TAXID[name]
    for term in (f'"{name}"[Scientific Name]', f'"{name}"[All Names]'):
        ids = ncbi("esearch.fcgi", db="taxonomy", term=term,
                   retmode="json").json()["esearchresult"]["idlist"]
        if len(ids) == 1:
            return ids[0]
        if ids:
            res = ncbi("esummary.fcgi", db="taxonomy", id=",".join(ids),
                       retmode="json").json()["result"]
            exact = sorted(
                (i for i in ids if res.get(i, {}).get(
                    "scientificname", "").lower() == name.lower()),
                key=lambda i: (res[i].get("rank", "").startswith(
                    ("sub", "infra", "super")), int(i)))
            if exact:
                return exact[0]
    return None


# taxid -> {taxid (current), name, lineage} 
# old merged IDs point to the current entry 
TAXA: Dict[str, Dict] = {}


def fetch_taxa(taxids) -> None:
    need = sorted({t for t in taxids if t and t not in TAXA})
    for i in range(0, len(need), 200):
        try:
            r = ncbi("efetch.fcgi", db="taxonomy",
                     id=",".join(need[i:i + 200]))
        except Exception as e:
            # without lineages, MeSH organisms fall back to their MeSH tree
            # and PubTator species are skipped
            logger.info(f"  Taxonomy lineage fetch failed, skipping: {e}")
            continue
        for taxon in etree.fromstring(r.content).findall("Taxon"):
            entry = {"taxid": taxon.findtext("TaxId"),
                     "name": taxon.findtext("ScientificName"),
                     "lineage": [x.findtext("TaxId")
                                 for x in taxon.findall("LineageEx/Taxon")]}
            for tid in [entry["taxid"]] + [a.text for a in
                                           taxon.findall("AkaTaxIds/TaxId")]:
                TAXA[tid] = entry


def taxon_role(tid: Optional[str]) -> Optional[str]:
    """Return "pathogen" or "host" from a taxon's lineage, or None."""
    taxon = TAXA.get(tid or "")
    if not taxon:
        return None
    lineage = set(taxon["lineage"]) | {tid, taxon["taxid"]}
    return ("pathogen" if lineage & PATHOGEN_ROOTS
            else "host" if lineage & HOST_ROOTS else None)


# ---- Reference files
def _download(*parts, url):
    # requests brings its own CA certificates; urllib fails without them
    return pystow.ensure("mira", "annotations", *parts, url=url,
                         download_kwargs={"backend": "requests"})


@lru_cache(maxsize=1)
def mesh_trees():
    """Return (UI -> tree numbers, UI -> name, tree number -> UI)."""
    trees, names, ui, name, numbers = {}, {}, None, None, []
    with open(_download("mesh", url=MESH_URL), encoding="utf-8") as fh:
        for line in list(fh) + ["*NEWRECORD"]:
            line = line.rstrip("\n")
            if line == "*NEWRECORD":
                if ui:
                    trees[ui], names[ui] = numbers, name
                ui, name, numbers = None, None, []
            elif line.startswith("MN = "):
                numbers.append(line[5:])
            elif line.startswith("MH = "):
                name = line[5:]
            elif line.startswith("UI = "):
                ui = line[5:]
    return trees, names, {t: u for u, ts in trees.items() for t in ts}


def in_branch(ui: str, branches) -> bool:
    return any(t == b or t.startswith(b + ".")
               for t in mesh_trees()[0].get(ui, []) for b in branches)


def disease_ok(ui: str) -> bool:
    return ui not in GENERIC_DISEASES and not in_branch(ui, ["C23"])


def mesh_ancestors(ui: str) -> set:
    trees, _, tree_to_ui = mesh_trees()
    parents = {".".join(t.split(".")[:i]) for t in trees.get(ui, [])
               for i in range(1, t.count(".") + 1)}
    return {tree_to_ui[p] for p in parents if p in tree_to_ui}


@lru_cache(maxsize=1)
def geonames():
    """Return lowercased place name -> [(id, name, kind, country, population)]
    for countries, admin1 regions, large cities, regions and synonyms."""
    names, cc_of = defaultdict(list), {}

    def put(name, gid, kind, cc, pop=0):
        names[name.lower()].append((gid, name, kind, cc, pop))
        cc_of.setdefault(gid, cc)

    with open(_download("geonames", url=GEONAMES_URL + "countryInfo.txt"),
              encoding="utf-8") as fh:
        for f in (l.rstrip("\n").split("\t") for l in fh
                  if not l.startswith("#")):
            put(f[4], f[16], "country", f[0], int(f[7] or 0))
    with open(_download("geonames",
                        url=GEONAMES_URL + "admin1CodesASCII.txt"),
              encoding="utf-8") as fh:
        for f in (l.rstrip("\n").split("\t") for l in fh):
            for name in {f[1], f[2]}:  # name and ASCII spelling
                put(name, f[3], "admin1", f[0].split(".")[0])
    with zipfile.ZipFile(_download(
            "geonames", url=GEONAMES_URL + "cities15000.zip")) as zf:
        for raw in zf.open("cities15000.txt"):
            f = raw.decode("utf-8").rstrip("\n").split("\t")
            if int(f[14] or 0) >= MIN_CITY_POPULATION:
                put(f[1], f[0], "city", f[8], int(f[14]))
    for gid, synonyms in PLACE_SYNONYMS.items():
        for name in synonyms:
            put(name, gid, "country", cc_of.get(gid, ""))
    for name, gid in REGIONS.items():
        put(name, gid, "region", "")
    return dict(names)


def best_place(candidates, context=frozenset()) -> tuple:
    """Pick one GeoNames entry: in a context country, then country > admin1
    > city, then by population."""
    return min(candidates, key=lambda x: (x[3] not in context,
                                          PLACE_KIND_RANK[x[2]], -x[4]))


def mesh_place(name: str) -> Optional[str]:
    """Return the GeoNames CURIE for a MeSH place heading, or None.

    Headings like "Africa, Western" are also tried reversed ("Western
    Africa").
    """
    head, _, qualifier = name.partition(", ")
    names = geonames()
    for v in (name, f"{qualifier} {head}" if qualifier else None):
        if v and v.lower() in names:
            return f"geonames:{best_place(names[v.lower()])[0]}"
    return None


@lru_cache(maxsize=2)
def spacy_model(name: str):
    """Load a spaCy model, or return None if spaCy or the model is missing."""
    try:
        import spacy
        return spacy.load(name, disable=["tagger", "parser", "lemmatizer",
                                         "attribute_ruler"])
    except (ImportError, OSError) as e:
        logger.info(f"  spaCy model {name!r} unavailable ({e}); skipping "
                    "places in the text")
        return None


# PHASE 1: FETCH THE PAPER
def fetch_paper(pmid: str) -> Dict:
    """Phase 1: Fetch the PubMed record and PubTator3 annotations

    Parameters
    ----------
    pmid :
        The PubMed ID

    Returns
    -------
    :
        The record (title, abstract, authors, mesh, supplementary) with its
        PubTator3 annotations under ``pubtator``
    """
    logger.info("PHASE 1: Fetching PubMed and PubTator3 records")
    root = etree.fromstring(ncbi("efetch.fcgi", db="pubmed", id=pmid,
                                 retmode="xml").content)
    citation = root.find("PubmedArticle/MedlineCitation")
    if citation is None:
        raise ValueError(f"No PubMed record for {pmid}")
    
    art = citation.find("Article")
    title = art.find("ArticleTitle")
    record = {
        "pmid": pmid,
        "title": "".join(title.itertext()) if title is not None else None,
        "abstract": " ".join("".join(x.itertext())
                             for x in art.findall("Abstract/AbstractText")),
        "authors": [a.findtext("CollectiveName") or " ".join(
            x for x in [a.findtext("ForeName"), a.findtext("LastName")] if x)
            for a in art.findall("AuthorList/Author")],
        "mesh": [{"ui": d.get("UI"), "name": d.text} for d in
                 citation.findall("MeshHeadingList/MeshHeading/"
                                  "DescriptorName")],
        "supplementary": [{"ui": s.get("UI"), 
                           "name": s.text,
                           "type": s.get("Type")} for s in
                          citation.findall("SupplMeshList/SupplMeshName")],
        "pubtator": [],
    }
    try:
        r = requests.get(PUBTATOR_URL, params={"pmids": pmid}, timeout=120)
        r.raise_for_status()
        record["pubtator"] = [
            {"type": a["infons"].get("type"), 
             "id": a["infons"].get("identifier") or "", 
             "text": a.get("text") or "",
             "name": a["infons"].get("name") or a["infons"].get("database")}
            for doc in r.json().get("PubTator3", [])
            for passage in doc["passages"] for a in passage["annotations"]]
        
    except Exception as e:
        logger.info(f"  WARNING: PubTator3 unavailable: {e}")
    logger.info(f"  {len(record['mesh'])} MeSH headings, "
                f"{len(record['pubtator'])} PubTator3 annotations")
    
    return record


# PHASE 2: COLLECT TERMS
def collect_terms(result: AnnotationResult, url: str,
                  spacy_model_name: Optional[str]) -> None:
    """Phase 2: Collect terms from MeSH, PubTator3 and the text

    Parameters
    ----------
    result :
        The pipeline result holding the fetched record; terms are added to it
    url :
        The MIRA DKG REST URL
    spacy_model_name :
        The spaCy model for places in the text, or None to skip them
    """
    logger.info("PHASE 2: Collecting terms")
    record = result.record
    _, mesh_names, _ = mesh_trees()

    # MeSH: diseases, organisms (by NCBI lineage, else MeSH tree), places.
    # Supplementary concepts carry their type as "stype".
    headings = record["mesh"] + [dict(s, stype=s["type"])
                                 for s in record["supplementary"]]
    organisms = {h["ui"]: organism_taxid(h) for h in headings
                 if is_organism_heading(h)}
    pubtator_species = [a["id"] for a in record["pubtator"]
                        if a["type"] == "Species" and a["id"].isdigit()]
    species_fixes = [t for t in PUBTATOR_SPECIES_FIX.values() if t]
    fetch_taxa(list(organisms.values()) + pubtator_species + species_fixes)
    for h in headings:
        ui = h["ui"]
        if is_disease_heading(h):
            result.add("diseases", pick_disease(ui, url), "mesh", h["name"],
                       ui)
        if ui in organisms:
            field_name, curie = mesh_organism_term(h, organisms[ui])
            result.add(field_name, curie, "mesh", h["name"])
        if in_branch(ui, ["Z01"]):
            result.add("locations", mesh_place(h["name"]), "mesh", h["name"])

    # PubTator3, with known errors corrected
    for a in record["pubtator"]:
        if a["type"] == "Disease":
            rule = next((r for r in DISEASE_TEXT_RULES
                         if r.pattern.search(a["text"])), None)
            if rule:
                _add_rule(result, rule, "pubtator")
            elif a["id"].startswith("MESH:"):
                ui = a["id"][5:]
                if ui in PUBTATOR_DISEASE_FIX:
                    ui = PUBTATOR_DISEASE_FIX[ui](a["text"])
                if ui and disease_ok(ui):
                    label = a["name"] if ui == a["id"][5:] \
                        else mesh_names.get(ui, a["text"])
                    result.add("diseases", pick_disease(ui, url), "pubtator",
                               label, ui)
        elif a["type"] == "Species" and a["id"].isdigit():
            tid = PUBTATOR_SPECIES_FIX.get(a["id"], a["id"])
            role = taxon_role(tid)
            if role:
                result.add(role_field(role), f"ncbitaxon:{TAXA[tid]['taxid']}",
                           "pubtator", TAXA[tid]["name"])

    # The text: mpox, which PubTator often leaves untagged, and places
    text = (record["title"] or "") + "\n" + (record["abstract"] or "")
    if MPOX_RULE.pattern.search(text):
        _add_rule(result, MPOX_RULE, "text")
    nlp = spacy_model(spacy_model_name) if spacy_model_name else None
    if nlp is not None:
        for curie, label in find_places(text, nlp):
            result.add("locations", curie, "spacy_text", label)

    for f in FIELDS:
        logger.info(f"  {f}: {len(result.terms[f])} term(s)")


def is_disease_heading(h: Dict) -> bool:
    """A supplementary disease, or a specific enough descriptor under
    Diseases (C) or Mental Disorders (F03)."""
    if h.get("stype") == "Disease":
        return True
    ui = h["ui"]
    if not disease_ok(ui):
        return False
    trees = mesh_trees()[0].get(ui, [])
    return any(t.startswith("C") for t in trees) or in_branch(ui, ["F03"])


def is_organism_heading(h: Dict) -> bool:
    """A supplementary organism, a descriptor in a pathogen branch, or a
    eukaryote descriptor other than the generic "Animals" heading."""
    ui = h["ui"]
    if h.get("stype") == "Organism" or in_branch(ui, PATH_TREES):
        return True
    return ui != ANIMAL_MESH and in_branch(ui, ["B01.050"])


def organism_taxid(h: Dict) -> Optional[str]:
    if h["ui"] == HUMANS_MESH:
        return "9606"
    return taxid_by_name(h["name"])


def role_field(role: str) -> str:
    return "pathogens" if role == "pathogen" else "hosts"


def mesh_organism_term(h: Dict, tid: Optional[str]) -> tuple:
    """Return (field, CURIE) for a MeSH organism heading.

    The role comes from the NCBI lineage; without one, pathogen branches and
    supplementary organisms count as pathogens and the rest as hosts. Without
    a taxid, the MeSH UI is used.
    """
    ui = h["ui"]
    role = taxon_role(tid)
    if role is None:
        is_pathogen = (in_branch(ui, PATH_TREES)
                       or h.get("stype") == "Organism")
        role = "pathogen" if is_pathogen else "host"
    if tid:
        curie = f"ncbitaxon:{TAXA.get(tid, {}).get('taxid', tid)}"
    else:
        curie = f"mesh:{ui}"
    return role_field(role), curie


def _add_rule(result: AnnotationResult, rule: DiseaseRule, source: str):
    result.add("diseases", rule.disease, source, rule.disease_label)
    result.terms["diseases"][rule.disease]["mesh_uis"] |= rule.mesh_uis
    result.add("pathogens", rule.pathogen, source, rule.pathogen_label)


def find_places(text: str, nlp) -> List[tuple]:
    """Return (GeoNames CURIE, label) for each place spaCy finds in the text.

    "Wuhan, China" gives two places. A name with several GeoNames entries
    resolves to one in a country the text names unambiguously, then by
    country > admin1 > city, then population.
    """
    names = geonames()

    def clean(s):
        s = re.sub(r"^the\s+", "", s.strip(), flags=re.I)  # "the UK"
        s = re.sub(r"['’]s$", "", s)  # "China's"
        return s.strip(" ,;:()")

    def lookup(s):
        for v in (s, s.rstrip("."), PLACE_SUFFIX.sub("", s)):
            if v.lower() in names:
                return names[v.lower()]

    spans = []
    for ent in nlp(text).ents:
        if ent.label_ not in ("GPE", "LOC"):
            continue
        # Use the whole span if it is a known place, else split on commas
        whole = clean(ent.text)
        if lookup(whole):
            parts = [whole]
        else:
            parts = [clean(p) for p in ent.text.split(",")]
        for s in parts:
            if not s:
                continue
            candidates = lookup(s)
            if candidates:
                spans.append((s, candidates))

    context = {c[0][3] for _, c in spans if len(c) == 1 and c[0][3]}
    places = {}
    for s, candidates in spans:
        gid, name, _, _, _ = best_place(candidates, context)
        places[f"geonames:{gid}"] = s if gid in REGIONS.values() else name
    return list(places.items())


# PHASE 3: DROP SUBSUMED TERMS
def _taxid(curie: str) -> str:
    return curie.split(":", 1)[1]


def pathogen_covers(narrow: str, broad: str) -> bool:
    """Checks whether `narrow` pathogen makes the `broad` pathogen redundant.
    `broad` is in the `narrow` pathogen's NCBI lineage."""
    if not (narrow.startswith("ncbitaxon:") and broad.startswith("ncbitaxon:")):
        return False
    lineage = TAXA.get(_taxid(narrow), {}).get("lineage", [])
    return _taxid(broad) in lineage


def drop_subsumed_terms(result: AnnotationResult) -> None:
    """Phase 3: Drop terms that a more specific term in the paper covers

    A disease is dropped when one of its MeSH UIs is an ancestor of another
    disease's; a pathogen when it is in another pathogen's NCBI lineage.
    Dropped terms move to ``result.subsumed``.

    Parameters
    ----------
    result :
        The pipeline result, changed in place
    """
    logger.info("PHASE 3: Dropping subsumed terms")
    diseases, pathogens = result.terms["diseases"], result.terms["pathogens"]
    broader = {r.disease: r.broader_mesh_uis for r in DISEASE_TEXT_RULES}

    def disease_ancestors(curie, term):
        """MeSH ancestors of the disease's UIs, plus the UIs a text rule
        files it under (with their ancestors)."""
        ancestors = set()
        for ui in term["mesh_uis"]:
            ancestors |= mesh_ancestors(ui)
        for ui in broader.get(curie, ()):
            ancestors |= mesh_ancestors(ui) | {ui}
        return ancestors

    anc = {c: disease_ancestors(c, t) for c, t in diseases.items()}
    covered = {"diseases": {}, "pathogens": {}}
    for c, t in diseases.items():
        # d covers c when c is an ancestor of d but not the other way round
        by = [d for d in diseases if d != c 
              and t["mesh_uis"] & anc[d]
              and not diseases[d]["mesh_uis"] & anc[c]]
        if by:
            covered["diseases"][c] = by

    for c in pathogens:
        by = [p for p in pathogens if p != c and pathogen_covers(p, c)]
        if by:
            covered["pathogens"][c] = by

    for a, dropped in covered.items():
        for b, by in dropped.items():
            result.subsumed[a][b] = dict(result.terms[a].pop(b),
                                         subsumed_by=by)
            logger.info(f"  {a}: dropped {b}, covered by {', '.join(by)}")


# PHASE 4: WRITE THE ANNOTATIONS
def write_annotations(template_model: TemplateModel,
                      result: AnnotationResult) -> Annotations:
    """Phase 4: Write the terms into the TemplateModel's annotations

    Title, abstract and authors are filled only where empty; the term fields
    are replaced; ``pubmed:<pmid>`` is added to the references.
    """
    logger.info("PHASE 4: Writing annotations")
    ann = template_model.annotations or Annotations()
    record = result.record
    ann.name = ann.name or record["title"]
    ann.description = ann.description or record["abstract"] or None
    ann.authors = ann.authors or [Author(name=n) for n in record["authors"]]
    if f"pubmed:{result.pmid}" not in ann.references:
        ann.references = list(ann.references) + [f"pubmed:{result.pmid}"]
    for f in FIELDS:
        setattr(ann, f, sorted(result.terms[f]))
    template_model.annotations = ann
    return ann


def annotate_template_model(
    template_model: Optional[TemplateModel],
    pmid: Optional[str] = None,
    dkg_rest_url: Optional[str] = None,
    spacy_model_name: Optional[str] = "en_core_web_trf",
) -> AnnotationResult:
    """Annotate a TemplateModel with the paper it was extracted from

    Parameters
    ----------
    template_model :
        The TemplateModel; its annotations are updated in place
    pmid :
        The source paper's PubMed ID. Defaults to the ``pubmed:`` reference
        in the model's annotations.
    dkg_rest_url :
        The MIRA DKG REST URL. Defaults to MIRA_REST_URL, the pystow config,
        or the public epi DKG.
    spacy_model_name :
        The spaCy model for places in the text, or None to skip them

    Returns
    -------
    :
        An AnnotationResult with the terms, the dropped terms and their
        provenance
    """
    if not pmid and template_model and template_model.annotations:
        pmid = next((r.split(":", 1)[1] for r in
                     template_model.annotations.references
                     if r.lower().startswith("pubmed:")), None)
    if not pmid:
        raise ValueError("No PubMed ID given or found in the model")
    result = AnnotationResult(pmid=str(pmid))
    logger.info(f"ANNOTATION PIPELINE (pubmed:{pmid})")

    try:
        result.record = fetch_paper(result.pmid)
        collect_terms(result, dkg_url(dkg_rest_url), spacy_model_name)
    except Exception as e:
        logger.info(f"  ERROR: {e} - stopping pipeline")
        result.status, result.error = "failed", str(e)
        return result
    drop_subsumed_terms(result)
    if not template_model:
        logger.info("  No TemplateModel given, skipping annotation write")
        return result
    result.annotations = write_annotations(template_model, result)
    logger.info(result)
    logger.info("PIPELINE COMPLETE")
    return result
