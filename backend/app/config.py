"""Settings read once from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    max_upload_bytes: int
    cors_origins: list[str]
    anthropic_api_key: str
    claude_model: str
    samples_dir: Path
    max_triangles: int


def load_settings() -> Settings:
    return Settings(
        data_dir=Path(os.environ.get("DATA_DIR", "/data")),
        max_upload_bytes=int(float(os.environ.get("MAX_UPLOAD_MB", "100")) * 1024 * 1024),
        cors_origins=[o.strip() for o in os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()],
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", "").strip(),
        claude_model=os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5"),
        samples_dir=Path(os.environ.get("SAMPLES_DIR", "/srv/samples")),
        # Memory grows with triangles, not file size. 0 = no cap (development).
        max_triangles=int(float(os.environ.get("MAX_TRIANGLES", "0"))),
    )
