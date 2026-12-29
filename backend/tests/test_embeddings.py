"""Loading the search model. What it finds is tested in test_ingestion.py and test_relevance.py."""

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app.services import embeddings


def test_the_model_is_loaded_once_even_if_many_ask_at_once(monkeypatch) -> None:
    """Each copy needs about 200 MB. With 10 of them, the API used 2 GB."""
    loaded = []

    class SlowEmbedder:
        def __init__(self, *_: object) -> None:
            loaded.append(self)
            time.sleep(0.05)

    monkeypatch.setattr(embeddings, "Embedder", SlowEmbedder)
    embeddings.load_embedder.cache_clear()
    everybody = Barrier(10)

    def ask(_: int) -> object:
        everybody.wait()
        return embeddings.get_embedder()

    try:
        with ThreadPoolExecutor(10) as people:
            received = list(people.map(ask, range(10)))
    finally:
        embeddings.load_embedder.cache_clear()
    assert len(loaded) == 1
    assert all(embedder is loaded[0] for embedder in received)
