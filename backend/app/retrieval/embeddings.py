from threading import Lock

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class EmbeddingService:
    """Sentence Transformers wrapper with lazy model loading and batch encoding."""

    _models: dict[str, object] = {}
    _lock = Lock()

    def __init__(self, model_name: str | None = None) -> None:
        settings = get_settings()
        self.model_name = model_name or settings.embedding_model_name
        self.batch_size = settings.embedding_batch_size

    def _get_model(self):
        with self._lock:
            if self.model_name not in self._models:
                from sentence_transformers import SentenceTransformer

                logger.info("Loading SentenceTransformer embedding model: %s", self.model_name)
                self._models[self.model_name] = SentenceTransformer(self.model_name)
            return self._models[self.model_name]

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
