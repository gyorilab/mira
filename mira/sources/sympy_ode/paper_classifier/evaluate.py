"""
Evaluates both trained models on data/test_positive_pmids.txt and
data/test_negative_pmids.txt, at each model's production threshold.

    python evaluate.py
"""

import numpy as np

from embedding_cache import fetch_and_embed, read_pmid_file
from metrics import (
    metrics_at_threshold,
    print_summary_table,
    ranking_metrics,
)
from feature_builder import build_feature_matrix
from model_io import load_model
from utils import (
    PRODUCTION_THRESHOLD,
    PU_BAGGING_MODEL_PATH,
    PU_BAGGING_PRODUCTION_THRESHOLD,
    PU_SPY_MODEL_PATH,
    TEST_EMBEDDINGS_CACHE,
    TEST_NEGATIVE_PMIDS_FILE,
    TEST_POSITIVE_PMIDS_FILE,
)

MODELS = [
    ("PU Spy (SVM)", PU_SPY_MODEL_PATH, PRODUCTION_THRESHOLD),
    ("PU Bagging", PU_BAGGING_MODEL_PATH, PU_BAGGING_PRODUCTION_THRESHOLD),
]


# Read both test lists and drop PMIDs that appear in both.
def load_test_pmids():
    """Returns (test_positive_pmids, test_negative_pmids) after cleanup."""
    test_pos = read_pmid_file(TEST_POSITIVE_PMIDS_FILE)
    test_neg = read_pmid_file(TEST_NEGATIVE_PMIDS_FILE)

    in_both = set(test_pos) & set(test_neg)
    if in_both:
        print(f"WARNING: {len(in_both)} PMIDs are in both test files; dropping them")
        test_pos = [p for p in test_pos if p not in in_both]
        test_neg = [p for p in test_neg if p not in in_both]

    return test_pos, test_neg


# Score both models on the test set and print the results.
def main():
    available = []
    for name, path, threshold in MODELS:
        if path.exists():
            available.append((name, path, threshold))
        else:
            print(f"Skipping {name}: no model at {path}")
    if not available:
        print("No trained models found. Run train.py first.")
        return

    test_pos, test_neg = load_test_pmids()
    labels = {p: 1 for p in test_pos} | {p: 0 for p in test_neg}
    found, embeddings, review_flags = fetch_and_embed(test_pos + test_neg, TEST_EMBEDDINGS_CACHE)
    X_test = build_feature_matrix(embeddings, review_flags)
    y_test = np.array([labels[p] for p in found])
    print(f"\nTest set: {y_test.sum()} positive, {len(y_test) - y_test.sum()} negative\n")

    rows = []
    for name, path, threshold in available:
        scores = load_model(path).predict_proba(X_test)[:, 1]
        rows.append((name, ranking_metrics(y_test, scores),
                     metrics_at_threshold(y_test, scores, threshold)))

    print_summary_table(rows)


if __name__ == "__main__":
    main()
