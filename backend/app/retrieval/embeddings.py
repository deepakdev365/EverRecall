import time
from threading import Lock

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class EmbeddingService:
    """Sentence Transformers wrapper with startup preloading, local-cache preference, and batch encoding."""

    _models: dict[str, object] = {}
    _lock = Lock()

    def __init__(self, model_name: str | None = None) -> None:
        settings = get_settings()
        self.model_name = model_name or settings.embedding_model_name
        self.batch_size = settings.embedding_batch_size

    def _get_model(self):
        if self.model_name in self._models:
            return self._models[self.model_name]

        with self._lock:
            if self.model_name not in self._models:
                from sentence_transformers import SentenceTransformer

                started = time.perf_counter()
                try:
                    # Try local HuggingFace cache first to avoid slow network checks on startup
                    model = SentenceTransformer(self.model_name, local_files_only=True)
                    logger.info(
                        "Loaded cached SentenceTransformer '%s' in %.1f ms",
                        self.model_name,
                        (time.perf_counter() - started) * 1000,
                    )
                except Exception:
                    logger.info("Downloading/loading SentenceTransformer '%s'...", self.model_name)
                    model = SentenceTransformer(self.model_name)
                    logger.info(
                        "Loaded SentenceTransformer '%s' in %.1f ms",
                        self.model_name,
                        (time.perf_counter() - started) * 1000,
                    )
                self._models[self.model_name] = model
            return self._models[self.model_name]

    def preload(self) -> float:
        """Warm the embedding model once at application startup; returns load duration in ms."""
        started = time.perf_counter()
        self._get_model()
        # Run a tiny warmup encode so PyTorch kernels are initialized before first user request
        self.embed_text("EverRecall startup warmup")
        return round((time.perf_counter() - started) * 1000, 2)

    def embed_text(self, text: str) -> list[float]:
        model = self._get_model()
        vec = model.encode(text, normalize_embeddings=True)
        return [float(x) for x in vec.tolist()]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        vecs = model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [[float(x) for x in row] for row in vecs.tolist()]


def get_embedding_service() -> EmbeddingService:
    return EmbeddingService()
