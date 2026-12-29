"""Text embeddings from a small model that runs locally (no API key, no cost, no data leaves).

An embedding is a list of numbers describing a text's meaning: texts about the same thing get
vectors pointing in a similar direction, which is what vector search compares.

The model is chosen with EMBEDDING_MODEL. Vectors from different models cannot be compared, so
search ignores chunks made by another model: after a change, documents must be processed again.
"""

from collections.abc import Iterator
from functools import lru_cache
from threading import Lock

from app.core.config import get_settings
from app.models.ingestion import EMBEDDING_DIMENSIONS

# Vector length of each supported model. The database column has a fixed length of 384
# (EMBEDDING_DIMENSIONS), so a model with another length also needs a migration.
MODEL_DIMENSIONS = {
    "BAAI/bge-small-en-v1.5": 384,  # default; English
    "sentence-transformers/all-MiniLM-L6-v2": 384,  # English
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2": 384,  # many languages
}
BATCH_SIZE = 32


def check_embedding_model(model: str) -> None:
    """Fail at startup with a clear message instead of on the first document."""
    dimensions = MODEL_DIMENSIONS.get(model)
    if dimensions != EMBEDDING_DIMENSIONS:
        raise RuntimeError(
            f"EMBEDDING_MODEL {model!r} is not supported. It must be listed in MODEL_DIMENSIONS "
            f"and produce {EMBEDDING_DIMENSIONS} numbers per text."
        )


class Embedder:
    def __init__(self, model: str, cache_dir: str | None) -> None:
        check_embedding_model(model)
        # Imported here because it is slow, and most processes never embed anything.
        from fastembed import TextEmbedding
        from tokenizers import Tokenizer

        self._model = TextEmbedding(model, cache_dir=cache_dir)
        tokenizer = self._model.model.tokenizer
        self.max_tokens: int = tokenizer.truncation["max_length"]
        # A copy that does not cut off at the limit, so that the real length can be measured.
        self._counter = Tokenizer.from_str(tokenizer.to_str())
        self._counter.no_truncation()
        self._counter.no_padding()

    def count_tokens(self, text: str) -> int:
        return len(self._counter.encode(text).ids)

    def embed(self, texts: list[str]) -> Iterator[list[float]]:
        """Yield one vector per text, in order. Documents and questions are treated alike."""
        for vector in self._model.embed(texts, batch_size=BATCH_SIZE):
            yield vector.tolist()


_loading = Lock()


@lru_cache
def load_embedder() -> Embedder:
    settings = get_settings()
    return Embedder(settings.embedding_model, settings.embedding_cache_dir)


def get_embedder() -> Embedder:
    """Load the model once per process, on first use.

    The lock is needed because lru_cache does not wait: ten first questions at the same moment would
    load ten models, and their memory is not given back.
    """
    with _loading:
        return load_embedder()
