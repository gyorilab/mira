"""
Loads the embedding model used to train and serve both classifiers.

allenai/specter2_base is not shipped as a ready-to-use
sentence-transformers checkpoint, so the encoder is assembled here.
"""

from sentence_transformers import SentenceTransformer, models

from utils import EMBEDDING_MAX_SEQUENCE_LENGTH, EMBEDDING_MODEL_NAME

# Build the SPECTER2 encoder: transformer + mean pooling + normalization.
def load_paper_embedder() -> SentenceTransformer:
    """Returns the SPECTER2 encoder, built to match training exactly."""
    base_transformer = models.Transformer(
        EMBEDDING_MODEL_NAME, max_seq_length=EMBEDDING_MAX_SEQUENCE_LENGTH
    )
    mean_pooling = models.Pooling(
        base_transformer.get_embedding_dimension(), pooling_mode="mean"
    )
    l2_normalize = models.Normalize()
    return SentenceTransformer(modules=[base_transformer, mean_pooling, l2_normalize])
