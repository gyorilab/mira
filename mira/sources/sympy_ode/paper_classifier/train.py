"""
Trains both models from data/positive_pmids.txt and data/unlabeled_pmids.txt.

    python train.py             # both models
    python train.py --spy       # just PU Spy (SVM)
    python train.py --bagging   # just PU Bagging
"""

import argparse

from embedding_cache import fetch_and_embed, read_pmid_file
from feature_builder import build_feature_matrix
from model_io import save_model
from pu_bagging import train_pu_bagging
from pu_spy import train_pu_spy
from utils import (
    POSITIVE_EMBEDDINGS_CACHE,
    POSITIVE_PMIDS_FILE,
    PU_BAGGING_MODEL_PATH,
    PU_SPY_MODEL_PATH,
    UNLABELED_EMBEDDINGS_CACHE,
    UNLABELED_PMIDS_FILE,
)

# Embed the training lists, then train and save the chosen models.
def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--spy", action="store_true", help="train only PU Spy (SVM)")
    parser.add_argument("--bagging", action="store_true", help="train only PU Bagging")
    args = parser.parse_args()

    # No flag means train both.
    train_spy = args.spy or not args.bagging
    train_bagging = args.bagging or not args.spy

    positive_pmids = read_pmid_file(POSITIVE_PMIDS_FILE)
    unlabeled_pmids = read_pmid_file(UNLABELED_PMIDS_FILE)
    overlap = set(positive_pmids) & set(unlabeled_pmids)
    if overlap:
        print(f"Removing {len(overlap)} PMIDs from the unlabeled set that are also positives")
        unlabeled_pmids = [p for p in unlabeled_pmids if p not in overlap]
    print(f"{len(positive_pmids)} positive, {len(unlabeled_pmids)} unlabeled PMIDs\n")

    _, p_emb, p_flags = fetch_and_embed(positive_pmids, POSITIVE_EMBEDDINGS_CACHE)
    _, u_emb, u_flags = fetch_and_embed(unlabeled_pmids, UNLABELED_EMBEDDINGS_CACHE)
    X_positive = build_feature_matrix(p_emb, p_flags)
    X_unlabeled = build_feature_matrix(u_emb, u_flags)
    print(f"\nFeature matrices: positive {X_positive.shape}, unlabeled {X_unlabeled.shape}\n")

    if train_spy:
        save_model(train_pu_spy(X_positive, X_unlabeled), PU_SPY_MODEL_PATH)
        print()
    if train_bagging:
        save_model(train_pu_bagging(X_positive, X_unlabeled), PU_BAGGING_MODEL_PATH)


if __name__ == "__main__":
    main()
