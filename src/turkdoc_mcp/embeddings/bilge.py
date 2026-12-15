import gc
import logging
import threading
from typing import Any

import torch
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)


class BilgeEmbedder:
    """Bilge-embedding-1B icin dusuk VRAM ve otomatik bellek bosaltmali sarmalayici."""

    def __init__(
        self,
        model_name: str = "BILGEM-AI/Bilge-embedding-1B",
        device: str = "auto",
        batch_size: int = 4,
        idle_timeout_sec: int = 300,
        vector_dim: int = 2048,
    ) -> None:
        self._model_name = model_name
        self._requested_device = device
        self._batch_size = batch_size
        self._idle_timeout_sec = idle_timeout_sec
        self._dimension = vector_dim

        self._model: SentenceTransformer | None = None
        self._active_device: str | None = None
        self._lock = threading.RLock()
        self._unload_timer: threading.Timer | None = None

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def _resolve_device_and_dtype(self) -> tuple[str, torch.dtype]:
        if self._requested_device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            device = self._requested_device

        if device == "cuda":
            dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        else:
            dtype = torch.float32
        return device, dtype

    def _cancel_timer(self) -> None:
        if self._unload_timer is not None:
            self._unload_timer.cancel()
            self._unload_timer = None

    def _schedule_unload(self) -> None:
        self._cancel_timer()
        if self._idle_timeout_sec <= 0:
            return
        timer = threading.Timer(self._idle_timeout_sec, self.unload)
        timer.daemon = True
        timer.start()
        self._unload_timer = timer

    def _get_model(self) -> SentenceTransformer:
        if self._model is not None:
            return self._model

        device, dtype = self._resolve_device_and_dtype()
        logger.info("Model yukleniyor: %s (device=%s, dtype=%s)", self._model_name, device, dtype)

        model_kwargs: dict[str, Any] = {"dtype": dtype}
        self._model = SentenceTransformer(
            self._model_name,
            device=device,
            trust_remote_code=True,
            model_kwargs=model_kwargs,
        )
        self._active_device = device
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        with self._lock:
            self._cancel_timer()
            model = self._get_model()
            with torch.inference_mode():
                vectors = model.encode(
                    texts,
                    prompt_name="document",
                    batch_size=self._batch_size,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
            self._schedule_unload()
            return vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        with self._lock:
            self._cancel_timer()
            model = self._get_model()
            with torch.inference_mode():
                vector = model.encode(
                    [text],
                    prompt_name="query",
                    batch_size=1,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
            self._schedule_unload()
            return vector[0].tolist()

    def get_peak_vram_mb(self) -> float | None:
        if self._active_device == "cuda" and torch.cuda.is_available():
            return round(torch.cuda.max_memory_allocated() / (1024**2), 1)
        return None

    def unload(self) -> None:
        with self._lock:
            self._cancel_timer()
            if self._model is None:
                return
            logger.info("Model bellekten bosaltiliyor (%s).", self._active_device)
            del self._model
            self._model = None
            gc.collect()
            if self._active_device == "cuda" and torch.cuda.is_available():
                torch.cuda.empty_cache()