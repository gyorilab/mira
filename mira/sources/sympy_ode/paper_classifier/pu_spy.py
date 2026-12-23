"""
PU Spy with a linear SVM as the final classifier.

Step 1: hide SPY_FRACTION of the positives as spies, train a rough
        classifier on (remaining positives = 1) vs (unlabeled = 0), and take
        the SPY_THRESHOLD_PERCENTILE-th percentile of spy scores as a cutoff.
        Unlabeled papers scoring below it are "reliable negatives".
Step 2: train the final linear SVM on all positives vs reliable negatives.
"""

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC

from utils import RANDOM_STATE, SPY_FRACTION, SPY_THRESHOLD_PERCENTILE


# Spy step: find unlabeled papers that score below almost all spies.
def select_reliable_negatives(X_positive: np.ndarray, X_unlabeled: np.ndarray):
    """Returns (reliable_negative_mask over X_unlabeled, spy threshold)."""
    rng = np.random.default_rng(RANDOM_STATE)
    n_spies = max(1, int(len(X_positive) * SPY_FRACTION))
    spy_idx = rng.choice(len(X_positive), size=n_spies, replace=False)
    keep = np.ones(len(X_positive), dtype=bool)
    keep[spy_idx] = False

    print(f"Spy step: hiding {n_spies} spies, training on {keep.sum()} positives "
          f"vs {len(X_unlabeled)} unlabeled")
    X_train = np.vstack([X_positive[keep], X_unlabeled])
    y_train = np.concatenate([np.ones(keep.sum()), np.zeros(len(X_unlabeled))])

    rough_clf = LogisticRegression(
        max_iter=2000, class_weight="balanced", random_state=RANDOM_STATE
    )
    rough_clf.fit(X_train, y_train)

    spy_scores = rough_clf.predict_proba(X_positive[spy_idx])[:, 1]
    unlabeled_scores = rough_clf.predict_proba(X_unlabeled)[:, 1]
    threshold = float(np.percentile(spy_scores, SPY_THRESHOLD_PERCENTILE))
    reliable_mask = unlabeled_scores < threshold

    print(f"  spy scores: min={spy_scores.min():.3f}, "
          f"{SPY_THRESHOLD_PERCENTILE}th pctile={threshold:.3f}, max={spy_scores.max():.3f}")
    print(f"  {reliable_mask.sum()} / {len(X_unlabeled)} unlabeled -> reliable negatives")
    if reliable_mask.sum() == 0:
        raise ValueError(
            "No reliable negatives found. The unlabeled set may be too small or "
            "too similar to the positives; try a larger SPY_THRESHOLD_PERCENTILE."
        )
    return reliable_mask, threshold


# Train the linear SVM on positives vs reliable negatives.
def train_final_svm(X_positive: np.ndarray, X_reliable_negative: np.ndarray) -> SVC:
    """Linear SVM with Platt-scaled probabilities (needed for thresholds)."""
    print(f"Training linear SVM on {len(X_positive)} positives + "
          f"{len(X_reliable_negative)} reliable negatives")
    X_train = np.vstack([X_positive, X_reliable_negative])
    y_train = np.concatenate([np.ones(len(X_positive)), np.zeros(len(X_reliable_negative))])
    clf = SVC(
        kernel="linear",
        C=1.0,
        probability=True,
        class_weight="balanced",
        random_state=RANDOM_STATE,
    )
    clf.fit(X_train, y_train)
    return clf


# Run the spy step, then train the final SVM.
def train_pu_spy(X_positive: np.ndarray, X_unlabeled: np.ndarray) -> SVC:
    reliable_mask, _ = select_reliable_negatives(X_positive, X_unlabeled)
    return train_final_svm(X_positive, X_unlabeled[reliable_mask])
