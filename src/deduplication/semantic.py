"""Optional multilingual semantic similarity (sentence-transformers).

Disabled by default because it needs ~1-2 GB of RAM and a model download; enable with
``AHI_SEMANTIC_DEDUP=true`` after ``pip install sentence-transformers``. When the
library is missing the matcher reports ``available = False`` and detection falls back
to lexical layers only.
"""

from __future__ import annotations

from src.core.config import SemanticSettings
from src.utils.log import get_logger

log = get_logger(__name__)


class SemanticMatcher:
    def __init__(self, settings: SemanticSettings):
        self.settings = settings
        self._model = None
        self.available = False
        if not settings.enabled:
            return
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]
        except ImportError:
            log.warning("AHI_SEMANTIC_DEDUP bật nhưng chưa cài sentence-transformers — bỏ qua lớp ngữ nghĩa")
            return
        try:
            self._model = SentenceTransformer(settings.model)
            self.available = True
        except Exception as exc:  # model download / memory errors
            log.warning("Không tải được model embeddings %s: %s", settings.model, exc)

    def similarities(self, text: str, others: list[str]) -> list[float]:
        if not self.available or not others:
            return [0.0] * len(others)
        vectors = self._model.encode([text, *others], normalize_embeddings=True)
        query, rest = vectors[0], vectors[1:]
        return [float((query * vec).sum()) for vec in rest]
