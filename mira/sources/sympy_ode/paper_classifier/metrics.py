"""Metrics for scored papers: ROC-AUC, PR-AUC, and threshold-based counts."""

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

# ROC-AUC and PR-AUC, which don't depend on a threshold.
def ranking_metrics(y_true: np.ndarray, scores: np.ndarray) -> dict:
    """Threshold-free metrics: how well the scores rank positives above negatives."""
    return {
        "roc_auc": roc_auc_score(y_true, scores),
        "pr_auc": average_precision_score(y_true, scores),
    }

# Recall, specificity, precision, F1, missed and FP at one threshold.
def metrics_at_threshold(y_true: np.ndarray, scores: np.ndarray, threshold: float) -> dict:
    """Counts and rates when papers scoring above `threshold` are called positive."""
    y_true = np.asarray(y_true).astype(bool)
    predicted = np.asarray(scores) > threshold
    tp = int((predicted & y_true).sum())
    fp = int((predicted & ~y_true).sum())
    fn = int((~predicted & y_true).sum())
    tn = int((~predicted & ~y_true).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "threshold": threshold,
        "recall": recall,
        "specificity": tn / (tn + fp) if tn + fp else 0.0,
        "precision": precision,
        "f1": f1,
        "missed": fn,
        "false_positives": fp,
    }

# Print one results row per model.
def print_summary_table(rows: list[tuple[str, dict, dict]]) -> None:
    """One row per model: (name, ranking_metrics, metrics_at_threshold)."""
    header = (f"{'Model':<16}{'ROC-AUC':>9}{'PR-AUC':>8}{'Thresh':>8}{'Recall':>8}"
              f"{'Spec':>7}{'Prec':>7}{'F1':>7}{'Missed':>8}{'FP':>7}")
    print(header)
    print("-" * len(header))
    for name, ranking, m in rows:
        print(f"{name:<16}{ranking['roc_auc']:>9.3f}{ranking['pr_auc']:>8.3f}"
              f"{m['threshold']:>8.2f}{m['recall']:>8.1%}{m['specificity']:>7.1%}"
              f"{m['precision']:>7.1%}{m['f1']:>7.1%}{m['missed']:>8}{m['false_positives']:>7}")
