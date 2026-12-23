"""Shared paths, hyperparameters, and thresholds for the pipeline."""

from pathlib import Path

PACKAGE_DIR = Path(__file__).parent.resolve()
DATA_DIR = PACKAGE_DIR / "data"
MODELS_DIR = PACKAGE_DIR / "models"

# Input data (plain text, one PMID per line)
POSITIVE_PMIDS_FILE = DATA_DIR / "positive_pmids.txt"
UNLABELED_PMIDS_FILE = DATA_DIR / "unlabeled_pmids.txt"
TEST_POSITIVE_PMIDS_FILE = DATA_DIR / "test_positive_pmids.txt"
TEST_NEGATIVE_PMIDS_FILE = DATA_DIR / "test_negative_pmids.txt"

# Embedding caches (auto-generated on first run, safe to delete)
POSITIVE_EMBEDDINGS_CACHE = DATA_DIR / "positive_embeddings_cache.npz"
UNLABELED_EMBEDDINGS_CACHE = DATA_DIR / "unlabeled_embeddings_cache.npz"
TEST_EMBEDDINGS_CACHE = DATA_DIR / "test_embeddings_cache.npz"

# Trained model outputs
PU_SPY_MODEL_PATH = MODELS_DIR / "pu_spy_svm_classifier.joblib"
PU_BAGGING_MODEL_PATH = MODELS_DIR / "pu_bagging_trees.joblib"

# -- Embedding model --
# Changing this requires re-embedding all data and retraining.
EMBEDDING_MODEL_NAME = "allenai/specter2_base"
EMBEDDING_MAX_SEQUENCE_LENGTH = 512
EMBEDDING_BATCH_SIZE = 64

# PU Spy (Spy technique) hyperparameters 
SPY_FRACTION = 0.20  # fraction of known positives hidden as spies
SPY_THRESHOLD_PERCENTILE = 5  # reliable-negative cutoff: Nth percentile of spy scores
RANDOM_STATE = 42  # fixes all random choices for reproducible training

# PU Bagging hyperparameters 
PU_BAGGING_TREE_COUNT = 1000
PU_BAGGING_TREE_MAX_DEPTH = 8
PU_BAGGING_TREE_MIN_SAMPLES_LEAF = 10

# Production threshold 
# Prioritizes recall, re-tune for your own use case.
PRODUCTION_THRESHOLD = 0.14
PU_BAGGING_PRODUCTION_THRESHOLD = 0.30  # PU Bagging scores run higher

# Review-flag feature
# PublicationType tags treated as "review-like" for the 769th feature.
REVIEW_LIKE_PUBLICATION_TYPES = {
    "Review",
    "Comparative Study",
    "Meta-Analysis",
    "Systematic Review",
    "Scoping Review",
}

EXPECTED_FEATURE_COUNT = 769  # 768 (embedding) + 1 (review flag)
