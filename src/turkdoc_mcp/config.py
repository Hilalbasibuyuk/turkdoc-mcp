import logging
import os
import sys
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Windows'ta Hugging Face symlink uyarisini susturur
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


class Settings(BaseSettings):
    """Uygulama genel yapilandirmasi (TURKDOC_* ortam degiskenleriyle ezilebilir)."""

    model_config = SettingsConfigDict(
        env_prefix="TURKDOC_",
        env_file=".env",
        extra="ignore",
    )

    docs_dir: Path = Field(default_factory=lambda: Path.cwd() / "docs")
    data_dir: Path = Field(default_factory=lambda: Path.cwd() / ".turkdoc_data")

    model_name: str = "BILGEM-AI/Bilge-embedding-1B"
    vector_dim: int = 2048
    device: str = "auto"  # "auto" | "cuda" | "cpu"
    batch_size: int = 4
    idle_timeout_sec: int = 300

    chunk_target_chars: int = 1800
    chunk_overlap_chars: int = 250

    rrf_k: int = 60
    dense_weight: float = 0.7
    bm25_weight: float = 0.3
    
    policy_file: Path | None = None
    default_policy: str = "mask_pii"  # "allow" | "mask_pii" | "deny"

    log_level: str = "INFO"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)


def configure_logging(level: str = "INFO") -> None:
    """Tum loglari yalnizca stderr'e yonlendirir (MCP stdio guvenligi)."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        stream=sys.stderr,
        force=True,
    )