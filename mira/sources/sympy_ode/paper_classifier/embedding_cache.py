"""
Fetches and embeds papers, caching results in .npz files.

The cache is keyed by PMID and saved after every chunk, so an interrupted
run resumes where it stopped. PMIDs with no title or abstract on PubMed are
remembered too, so they aren't refetched on every run.

Delete a cache file whenever EMBEDDING_MODEL_NAME changes in utils.py.
"""

import functools
from pathlib import Path

import numpy as np

from feature_builder import build_paper_text, compute_review_flag
from pubmed_fetcher import fetch_pubmed_records
from utils import EMBEDDING_BATCH_SIZE, EMBEDDING_MODEL_NAME

EMBED_CHUNK_SIZE = 2000  # PMIDs fetched + embedded between cache saves
EMBEDDING_DIM = 768


# Load SPECTER2 once and reuse it for the rest of the run.
@functools.cache
def _get_embedder():
    """Loads SPECTER2 on first use; later calls return the same model."""
    from embedder import load_paper_embedder
    print(f"Loading embedding model {EMBEDDING_MODEL_NAME}...")
    return load_paper_embedder()


# Stack embeddings into one matrix; an empty list gives a (0, 768) matrix.
def _stack(embeddings: list) -> np.ndarray:
    if not embeddings:
        return np.zeros((0, EMBEDDING_DIM), dtype=np.float32)
    return np.stack(embeddings).astype(np.float32)


# Read a one-PMID-per-line file, dropping blanks and duplicates.
def read_pmid_file(path: Path) -> list[str]:
    """One PMID per line; blank lines and duplicates dropped, order kept."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"PMID file not found: {path}")
    seen = set()
    pmids = []
    for line in path.read_text(encoding="utf-8").splitlines():
        pmid = line.strip()
        if pmid and pmid not in seen:
            seen.add(pmid)
            pmids.append(pmid)
    return pmids


# Read a saved cache into {pmid: (embedding, flag)} plus no-text PMIDs.
def _load_cache(cache_path: Path):
    if not cache_path.exists():
        return {}, set()
    data = np.load(cache_path, allow_pickle=False)
    if str(data["model_name"]) != EMBEDDING_MODEL_NAME:
        raise ValueError(
            f"{cache_path.name} was built with {data['model_name']}, but utils.py "
            f"uses {EMBEDDING_MODEL_NAME}. Delete the cache and rerun."
        )
    cache = {
        str(pmid): (embedding, int(flag))
        for pmid, embedding, flag in zip(
            data["pmids"], data["embeddings"], data["review_flags"]
        )
    }
    no_text = set(str(p) for p in data["no_text_pmids"])
    return cache, no_text


# Write the cache to disk as an .npz file.
def _save_cache(cache_path: Path, cache: dict, no_text: set) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    pmids = list(cache)
    np.savez(
        cache_path,
        pmids=np.array(pmids, dtype=str),
        embeddings=_stack([cache[p][0] for p in pmids]),
        review_flags=np.array([cache[p][1] for p in pmids], dtype=np.int8),
        no_text_pmids=np.array(sorted(no_text), dtype=str),
        model_name=np.array(EMBEDDING_MODEL_NAME),
    )


# Return embeddings and review flags, fetching only uncached PMIDs.
def fetch_and_embed(pmids: list[str], cache_path: Path):
    """Returns (found_pmids, embeddings, review_flags) in the input order.

    PMIDs with no title/abstract on PubMed are left out of the result and
    reported.
    """
    cache_path = Path(cache_path)
    cache, no_text = _load_cache(cache_path)
    todo = [p for p in pmids if p not in cache and p not in no_text]
    if todo:
        print(f"{cache_path.name}: {len(pmids) - len(todo)} cached, embedding {len(todo)} new")
        embedder = _get_embedder()
        for start in range(0, len(todo), EMBED_CHUNK_SIZE):
            chunk = todo[start:start + EMBED_CHUNK_SIZE]
            records = fetch_pubmed_records(chunk)
            texts, kept_pmids, kept_flags = [], [], []
            for pmid in chunk:
                record = records.get(pmid)
                text = (
                    build_paper_text(record["title"], record["abstract"])
                    if record else ""
                )
                if not text:
                    no_text.add(pmid)
                    continue
                texts.append(text)
                kept_pmids.append(pmid)
                kept_flags.append(compute_review_flag(record["publication_types"]))
            if texts:
                embeddings = embedder.encode(
                    texts,
                    batch_size=EMBEDDING_BATCH_SIZE,
                    show_progress_bar=True,
                    convert_to_numpy=True,
                )
                for pmid, embedding, flag in zip(kept_pmids, embeddings, kept_flags):
                    cache[pmid] = (embedding, flag)
            _save_cache(cache_path, cache, no_text)
    else:
        print(f"{cache_path.name}: all {len(pmids)} PMIDs already cached")

    found = [p for p in pmids if p in cache]
    missing = len(pmids) - len(found)
    if missing:
        print(f"  {missing} PMIDs had no title/abstract on PubMed and were skipped")
    embeddings = _stack([cache[p][0] for p in found])
    review_flags = np.array([cache[p][1] for p in found], dtype=np.int8)
    return found, embeddings, review_flags
