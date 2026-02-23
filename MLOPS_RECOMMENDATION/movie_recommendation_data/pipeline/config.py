from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import os
import json
from datetime import datetime, timezone

# Resolve repo root no matter where we run from:
#   movie_recommendation_data/
#     pipeline/
#       config.py  ← this file
REPO_ROOT = Path(__file__).resolve().parents[1]  # go up 2: pipeline/ -> package/ -> repo root

CONFIG_PATH = REPO_ROOT / "config.json"
DEFAULT_DATA_DIR = REPO_ROOT / "data" / "collected"


def _resolve_storage_dir() -> Path:
    """Best-effort attempt to mirror whatever storage path the collector uses."""
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        storage_dir = cfg.get("storage", {}).get("data_dir")
        if not storage_dir:
            return DEFAULT_DATA_DIR
        resolved = Path(os.path.expandvars(storage_dir)).expanduser()
        if not resolved.is_absolute():
            resolved = (REPO_ROOT / resolved).resolve()
        return resolved
    except Exception:
        return DEFAULT_DATA_DIR


_STORAGE_DIR = _resolve_storage_dir()


@dataclass
class Paths:
    # Default directories relative to repo root, but allow env overrides.
    root: Path = REPO_ROOT
    db_path: Path = Path(os.getenv("DB_PATH", str(_STORAGE_DIR / "movie_data.db")))
    processed_dir: Path = Path(os.getenv("PROCESSED_DIR", str(REPO_ROOT/ "data" / "processed")))
    models_dir: Path = Path(os.getenv("MODELS_DIR", str(REPO_ROOT / "models")))
    reports_dir: Path = Path(os.getenv("REPORTS_DIR", str(REPO_ROOT / "reports")))
    telemetry_dir: Path = Path(os.getenv("TELEMETRY_DIR", str(REPO_ROOT / "data" / "telemetry")))

    def stamped(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
