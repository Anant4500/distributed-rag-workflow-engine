"""Text embeddings from a small model that runs locally (no API key, no cost, no data leaves).

An embedding is a list of 384 numbers describing a text's meaning: texts about the same thing get
vectors pointing in a similar direction, which is what vector search compares.
"""

from collections.abc import Iterator
from functools import lru_cache

from app.core.config import get_settings

# Vectors from different models cannot be compared. Changing the model means embedding every
# document again (and a migration if the number of dimensions changes).
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
MAX_TOKENS = 512
BATCH_SIZE = 32


class Embedder:
    def __init__(self, cache_dir: str | None) -> None:
        # Imported here because it is slow, and most processes never embed anything.
        from fastembed import TextEmbedding
        from tokenizers import Tokenizer

        self._model = TextEmbedding(EMBEDDING_MODEL, cache_dir=cache_dir)
        # A copy that does not cut off at the limit, so that the real length can be measured.
        self._counter = Tokenizer.from_str(self._model.model.tokenizer.to_str())
        self._counter.no_truncation()
        self._counter.no_padding()

    def count_tokens(self, text: str) -> int:
        return len(self._counter.encode(text).ids)

    def embed(self, texts: list[str]) -> Iterator[list[float]]:
        """Yield one vector per text, in order, computed in batches."""
        for vector in self._model.passage_embed(texts, batch_size=BATCH_SIZE):
            yield vector.tolist()


@lru_cache
def get_embedder() -> Embedder:
    """Load the model once per process, on first use."""
    return Embedder(get_settings().embedding_cache_dir)
