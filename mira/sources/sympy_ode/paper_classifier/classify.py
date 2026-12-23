"""
Scores a list of PMIDs with PU Spy (SVM) and writes a TSV sorted by score.

    python classify.py my_pmids.txt
    python classify.py my_pmids.txt --threshold 0.5 -o out.tsv

The default threshold (PRODUCTION_THRESHOLD, 0.14) favors recall and was
tuned on a pre-filtered candidate set. On large unfiltered lists, where
positives are rare, a higher threshold keeps false positives manageable.
"""

import argparse
import csv
from pathlib import Path

from embedding_cache import fetch_and_embed, read_pmid_file
from feature_builder import build_feature_matrix
from model_io import load_model
from utils import DATA_DIR, PRODUCTION_THRESHOLD, PU_SPY_MODEL_PATH


# Score every PMID in a file and write a ranked TSV.
def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pmid_file", type=Path)
    parser.add_argument("--threshold", type=float, default=PRODUCTION_THRESHOLD,
                        help=f"cutoff for predicted_positive (default {PRODUCTION_THRESHOLD})")
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()

    output = args.output or args.pmid_file.with_name(f"{args.pmid_file.stem}_scores.tsv")
    cache = DATA_DIR / f"{args.pmid_file.stem}_embeddings_cache.npz"
    # PU Spy is the production model. To use PU Bagging instead, load
    # PU_BAGGING_MODEL_PATH and use PU_BAGGING_PRODUCTION_THRESHOLD (utils.py).
    model = load_model(PU_SPY_MODEL_PATH)

    pmids = read_pmid_file(args.pmid_file)
    found, emb, flags = fetch_and_embed(pmids, cache)
    scores = model.predict_proba(build_feature_matrix(emb, flags))[:, 1]

    ranked = sorted(zip(found, scores), key=lambda pair: pair[1], reverse=True)
    with open(output, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(["pmid", "score", "predicted_positive"])
        for pmid, score in ranked:
            writer.writerow([pmid, f"{score:.4f}", int(score > args.threshold)])

    n_positive = int((scores > args.threshold).sum())
    print(f"\n{n_positive} / {len(found)} papers scored > {args.threshold}. Wrote {output}")


if __name__ == "__main__":
    main()
