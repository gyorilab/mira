"""
Fetches title, abstract, and publication types for PMIDs via PubMed efetch.
"""

import os
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
EFETCH_BATCH_SIZE = 200
MAX_RETRIES = 4
RETRY_BACKOFF_SECONDS = 3


# All text inside an XML element, including text in nested tags.
def _element_text(element) -> str:
    """All nested text of an element, whitespace-normalized."""
    if element is None:
        return ""
    return " ".join("".join(element.itertext()).split())


# Pull PMID, title, abstract and publication types from one record.
def _parse_article(article) -> dict | None:
    pmid = article.findtext("MedlineCitation/PMID")
    if not pmid:
        return None
    title = _element_text(article.find(".//Article/ArticleTitle"))
    # Matches utils_efetch.py, which trained the production model: every
    # AbstractText in the record, with its section label kept
    # ("BACKGROUND: ..."), joined by spaces.
    abstract_parts = []
    for part in article.findall(".//AbstractText"):
        label = part.get("Label", "")
        text = _element_text(part)
        abstract_parts.append(f"{label}: {text}" if label else text)
    abstract = " ".join(abstract_parts)
    publication_types = []
    for pt in article.findall(".//PublicationTypeList/PublicationType"):
        publication_types.append(_element_text(pt))
    return {
        "pmid": pmid.strip(),
        "title": title,
        "abstract": abstract,
        "publication_types": publication_types,
    }


# Request up to 200 PMIDs from PubMed, retrying on failures.
def _fetch_batch_xml(pmid_batch: list[str], api_key: str | None):
    params = {"db": "pubmed", "id": ",".join(pmid_batch), "retmode": "xml"}
    if api_key:
        params["api_key"] = api_key
    body = urllib.parse.urlencode(params).encode()
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            with urllib.request.urlopen(EFETCH_URL, data=body, timeout=60) as response:
                return ET.fromstring(response.read())
        except (OSError, ET.ParseError) as error:
            last_error = error
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_BACKOFF_SECONDS * 2 ** attempt)
    raise RuntimeError(
        f"efetch failed after {MAX_RETRIES} attempts "
        f"(first PMID in batch: {pmid_batch[0]}): {last_error}"
    )


# Fetch records for any number of PMIDs, in polite batches of 200.
def fetch_pubmed_records(pmids: list[str], verbose: bool = True) -> dict[str, dict]:
    """Returns {pmid: {"title", "abstract", "publication_types"}}.

    PMIDs PubMed doesn't return (deleted, book chapters, typos) are simply
    absent from the result.
    """
    api_key = os.environ.get("NCBI_API_KEY")
    delay_seconds = 0.11 if api_key else 0.34
    records = {}
    for start in range(0, len(pmids), EFETCH_BATCH_SIZE):
        batch = pmids[start:start + EFETCH_BATCH_SIZE]
        root = _fetch_batch_xml(batch, api_key)
        for article in root.findall("PubmedArticle"):
            record = _parse_article(article)
            if record:
                records[record["pmid"]] = record
        if verbose:
            done = min(start + EFETCH_BATCH_SIZE, len(pmids))
            print(f"  fetched {done}/{len(pmids)} PMIDs", end="\r", flush=True)
        time.sleep(delay_seconds)
    if verbose and pmids:
        print()
    return records
