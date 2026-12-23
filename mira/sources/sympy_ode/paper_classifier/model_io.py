"""Saves and loads trained models, checking the feature count on load."""

from pathlib import Path

import joblib
from utils import EXPECTED_FEATURE_COUNT

# Save a trained model to a .joblib file.
def save_model(model, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    print(f"Saved model to {path}")

# Load a model and check it expects 769 features.
def load_model(path: Path):
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"No model at {path}. Run train.py first.")
    model = joblib.load(path)
    n_features = getattr(model, "n_features_in_", None)
    if n_features is not None and n_features != EXPECTED_FEATURE_COUNT:
        raise ValueError(
            f"{path.name} expects {n_features} features, but this pipeline builds "
            f"{EXPECTED_FEATURE_COUNT}. It was trained with a different feature setup."
        )
    return model
