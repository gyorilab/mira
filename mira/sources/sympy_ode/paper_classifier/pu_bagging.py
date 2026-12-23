"""
PU Bagging classifier.

Each tree is trained on all positives vs a bootstrap sample of the
unlabeled set the same size as the positive set. The ensemble score is the
mean positive-class probability across trees.
"""

import numpy as np
from sklearn.tree import DecisionTreeClassifier

from utils import (
    PU_BAGGING_TREE_COUNT,
    PU_BAGGING_TREE_MAX_DEPTH,
    PU_BAGGING_TREE_MIN_SAMPLES_LEAF,
    RANDOM_STATE,
)

class PUBaggingEnsemble:
    """Bag of decision trees with a scikit-learn-style predict_proba."""

    # Store the trees and the feature count they expect.
    def __init__(self, trees: list, n_features_in: int):
        self.trees = trees
        self.n_features_in_ = n_features_in

    # Average the trees' scores into one probability per paper.
    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        positive = np.mean([tree.predict_proba(X)[:, 1] for tree in self.trees], axis=0)
        return np.column_stack([1 - positive, positive])


# Train 1000 trees, each on all positives plus a random unlabeled sample.
def train_pu_bagging(X_positive: np.ndarray, X_unlabeled: np.ndarray) -> PUBaggingEnsemble:
    rng = np.random.default_rng(RANDOM_STATE)
    sample_size = len(X_positive)
    print(f"Training PU Bagging: {PU_BAGGING_TREE_COUNT} trees, each on "
          f"{len(X_positive)} positives + {sample_size} bootstrapped unlabeled")

    y_train = np.concatenate([np.ones(len(X_positive)), np.zeros(sample_size)])
    oob_score_sum = np.zeros(len(X_unlabeled))
    oob_count = np.zeros(len(X_unlabeled))
    trees = []
    for i in range(PU_BAGGING_TREE_COUNT):
        sample_idx = rng.choice(len(X_unlabeled), size=sample_size, replace=True)
        tree = DecisionTreeClassifier(
            max_depth=PU_BAGGING_TREE_MAX_DEPTH,
            min_samples_leaf=PU_BAGGING_TREE_MIN_SAMPLES_LEAF,
            random_state=RANDOM_STATE + i,
        )
        tree.fit(np.vstack([X_positive, X_unlabeled[sample_idx]]), y_train)
        trees.append(tree)

        out_of_bag = np.ones(len(X_unlabeled), dtype=bool)
        out_of_bag[sample_idx] = False
        if out_of_bag.any():
            oob_score_sum[out_of_bag] += tree.predict_proba(X_unlabeled[out_of_bag])[:, 1]
            oob_count[out_of_bag] += 1
        if (i + 1) % 100 == 0:
            print(f"  {i + 1}/{PU_BAGGING_TREE_COUNT} trees", end="\r", flush=True)
    print()

    scored = oob_count > 0
    if scored.any():
        oob_scores = oob_score_sum[scored] / oob_count[scored]
        print(f"  out-of-bag unlabeled scores: median={np.median(oob_scores):.3f}, "
              f"{(oob_scores >= 0.5).sum()} of {scored.sum()} score >= 0.5 "
              "(likely hidden positives)")
    return PUBaggingEnsemble(trees, X_positive.shape[1])
