"""
Builds the model input: paper text for the embedder, and the final
769-feature matrix (768-dim embedding + 1 review flag).
"""

import numpy as np

from utils import EXPECTED_FEATURE_COUNT, REVIEW_LIKE_PUBLICATION_TYPES


# Join title and abstract into the text SPECTER2 reads.
def build_paper_text(title: str, abstract: str) -> str:
    title = title or ""
    abstract = abstract or ""
    return (title + " " + abstract).strip()


# 1 if PubMed tags the paper as review-like, else 0.
def compute_review_flag(publication_types: list[str]) -> int:
    """1 if any PubMed PublicationType is review-like, else 0."""
    for pt in publication_types:
        if pt in REVIEW_LIKE_PUBLICATION_TYPES:
            return 1
    return 0


# Attach the review flag to the embeddings: 769 features per paper.
def build_feature_matrix(embeddings: np.ndarray, review_flags: np.ndarray) -> np.ndarray:
    """Stacks embeddings and the review flag into the (n, 769) feature matrix."""
    embeddings = np.asarray(embeddings, dtype=np.float32)
    review_flags = np.asarray(review_flags, dtype=np.float32).reshape(-1, 1)
    if len(embeddings) != len(review_flags):
        raise ValueError(
            f"{len(embeddings)} embeddings but {len(review_flags)} review flags"
        )
    features = np.hstack([embeddings, review_flags])
    if features.shape[1] != EXPECTED_FEATURE_COUNT:
        raise ValueError(
            f"Built {features.shape[1]} features, expected {EXPECTED_FEATURE_COUNT}. "
            "Check that the embedding model is the one in utils.py."
        )
    return features
