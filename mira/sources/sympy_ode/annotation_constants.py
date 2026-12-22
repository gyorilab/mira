import re
from typing import FrozenSet, NamedTuple

DEFAULT_DKG_URL = ("http://mira-epi-dkg-lb-dc1e19b273dedaa2.elb.us-east-1."
                   "amazonaws.com/api")
EUTILS_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
PUBTATOR_URL = ("https://www.ncbi.nlm.nih.gov/research/pubtator3-api/"
                "publications/export/biocjson")
MESH_URL = ("https://nlmpubs.nlm.nih.gov/projects/mesh/2025/asciimesh/"
            "d2025.bin")
GEONAMES_URL = "https://download.geonames.org/export/dump/"

# ---- MeSH
#: Pathogen branches: viruses, bacteria, and parasite/fungus groups
PATH_TREES = ["B03", "B04", "B01.043", "B01.268", "B01.300", "B01.625",
              "B01.050.500.500"]

#: Too general to annotate: Infections, Communicable Diseases, Death, Disease,
#: Disease Susceptibility, Pandemics, Disease Progression, Neoplasms
GENERIC_DISEASES = {"D007239", "D003141", "D003643", "D004194", "D004198",
                    "D058873", "D018450", "D009369"}
HUMANS_MESH, ANIMAL_MESH = "D006801", "D000818"

#: MeSH organism headings whose wording NCBI Taxonomy doesn't share
MESH_ORGANISM_TAXID = {
    "SARS-CoV-2 variants": "2697049", 
    "HIV": "12721",
    "Influenza A Virus, H1N1 Subtype": "114727",
    "Influenza A Virus, H5N1 Subtype": "102793",
    "Influenza A Virus, H3N2 Subtype": "119210",
    "Influenza A Virus, H7N9 Subtype": "333278",
    "Coronavirus": "2501931",
}

# ---- NCBI Taxonomy
#: Viruses, Bacteria, Fungi, Apicomplexa, Kinetoplastea, Platyhelminthes,
#: Nematoda, Parabasalia, Amoebozoa, Myxozoa, Varroidae,
#: Acanthocephala, Pyemotidae
PATHOGEN_ROOTS = {"10239", "2", "4751", "5794", "5653", "6231", "6157",
                  "554915", "5719", "35581", "109261", "10232",
                  "6948"}
HOST_ROOTS = {"33208", "33090"}  # Metazoa, Viridiplantae


# ---- PubTator corrections, found by tracing the text behind bad IDs
#: Species ID -> corrected ID (None drops the mention)
PUBTATOR_SPECIES_FIX = {
    "694013": None,     # "coronavirus" -> Gammacoronavirus
    "629395": "2"       # "bacteria" -> a stick-insect genus
}

#: Disease MeSH UI -> function of the mention text giving the corrected UI
#: (None drops the mention)
PUBTATOR_DISEASE_FIX = {
    # "TB" -> Tuberculosis, Meningeal
    "D014390": lambda t: "D014390" if re.search("mening", t, re.I)
    else "D014376",
    # "SARS-CoV2" -> SARS; "coronavirus disease" -> Coronavirus Infections
    "D045169": lambda t: "D000086382" if re.search("cov|coronavirus", t,
                                                   re.I) else "D045169",
    "D018352": lambda t: "D000086382" if re.search("disease|covid", t,
                                                   re.I) else "D018352",
}
class DiseaseRule(NamedTuple):
    """A disease PubTator misses or files too broadly, found by its text."""
    pattern: re.Pattern
    disease: str
    disease_label: str
    pathogen: str
    pathogen_label: str
    mesh_uis: FrozenSet[str] = frozenset()
    broader_mesh_uis: FrozenSet[str] = frozenset()

MPOX_RULE = DiseaseRule(
    pattern=re.compile(r"\b(h?mpx|m-?pox|monkey ?pox)\b", re.I),
    disease="doid:3292", disease_label="Mpox",
    pathogen="ncbitaxon:10244", pathogen_label="Monkeypox virus",
    mesh_uis=frozenset({"D045908"}))
MERS_RULE = DiseaseRule(
    pattern=re.compile(r"\bMERS\b|Middle East respiratory syndrome", re.I),
    disease="doid:0080642", disease_label="Middle East respiratory syndrome",
    pathogen="ncbitaxon:1335626",
    pathogen_label="Middle East respiratory syndrome-related coronavirus",
    broader_mesh_uis=frozenset({"D018352"}))  # Coronavirus Infections
DISEASE_TEXT_RULES = [MPOX_RULE, MERS_RULE]

# ---- Places in the text (GeoNames)
MIN_CITY_POPULATION = 300000
AFRICA, ASIA, EUROPE = "6255146", "6255147", "6255148"
N_AMERICA, S_AMERICA, OCEANIA = "6255149", "6255150", "6255151"

#: Continents and sub-regions (sub-regions map to their continent)
REGIONS = {
    "Africa": AFRICA, "Asia": ASIA, "Europe": EUROPE, "Oceania": OCEANIA,
    "North America": N_AMERICA, "South America": S_AMERICA,
    "Central America": N_AMERICA, "Caribbean": N_AMERICA,
    "Northern America": N_AMERICA,
    **{f"{d} Africa": AFRICA for d in (
        "West Western East Eastern Central Southern North Northern "
        "Sub-Saharan Subsaharan").split()},
    **{f"{d} Asia": ASIA for d in (
        "South Southern Southeast South-East East Eastern Central West "
        "Western").split()},
    "South East Asia": ASIA,
    **{f"{d} Europe": EUROPE for d in (
        "Western West Eastern East Northern Southern Central").split()},
}

#: Abbreviations and alternative names used in abstracts
PLACE_SYNONYMS = {
    "6252001": ["USA", "US", "U.S.", "U.S", "U.S.A.", "U.S.A",
                "United States of America"],
    "2635167": ["UK", "U.K.", "Britain", "Great Britain"],
    "1835841": ["South Korea", "Korea", "Republic of Korea", "ROK"],
    "1814991": ["Mainland China"], "1819730": ["Hong Kong", "HK"],
    "203312": ["DRC", "Democratic Republic of Congo",
               "Democratic Republic of the Congo"],
    "2287781": ["Côte d'Ivoire", "Cote d'Ivoire"],
    "2750405": ["Netherlands"], "3077311": ["Czech Republic"],
    "298795": ["Türkiye", "Turkiye"], "290557": ["UAE"], "102358": ["KSA"],
}

PLACE_KIND_RANK = {"country": 0, "region": 0, "admin1": 1, "city": 2}
PLACE_SUFFIX = re.compile(r"\s+(Province|State|Region|City|Prefecture|"
                          r"Municipality|District)$", re.I)