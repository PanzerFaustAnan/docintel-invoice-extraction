"""Text embeddings for semantic search, computed locally (no API key, no cost per call).

fastembed runs the small BAAI/bge-small-en-v1.5 model with ONNX on the CPU. The model
(about 130 MB) is downloaded once on first use.
"""
from functools import lru_cache

from app.config import settings

MAX_EMBED_CHARS = 2000  # the model reads ~512 tokens; longer text is cut anyway


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding  # imported here so tests and the API start fast
    return TextEmbedding(settings.embedding_model)


def embed_passages(texts: list[str]) -> list[list[float]]:
    """Embeddings for stored text (document pages)."""
    return [v.tolist() for v in _model().passage_embed([t[:MAX_EMBED_CHARS] for t in texts])]


def embed_query(text: str) -> list[float]:
    """Embedding for a search question. bge models use a slightly different form for queries."""
    return next(iter(_model().query_embed([text]))).tolist()
