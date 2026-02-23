from __future__ import annotations
from pathlib import Path
import sqlite3
import pandas as pd
from .config import Paths
import re

def ensure_dirs(p: Paths):
    p.processed_dir.mkdir(parents=True, exist_ok=True)
    (p.root / "data/collected").mkdir(parents=True, exist_ok=True)
    p.models_dir.mkdir(parents=True, exist_ok=True)
    p.reports_dir.mkdir(parents=True, exist_ok=True)
    p.telemetry_dir.mkdir(parents=True, exist_ok=True)

def run(paths: Paths) -> Path:
    """Extract from SQLite -> write processed parquet under a timestamped folder."""
    ensure_dirs(paths)
    out_dir = paths.processed_dir / f"run_{paths.stamped()}"
    out_dir.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(paths.db_path)
    try:
        ev = pd.read_sql_query("SELECT user_id, movie_id, event_type, timestamp, rating FROM events", con)
        mv = None
        try:
            mv = pd.read_sql_query("SELECT movie_id, title, genres FROM movies", con)
        except Exception:
            pass
    finally:
        con.close()

    # basic cleaning
    ev["timestamp"] = ev["timestamp"].astype(str).apply(
    lambda x: re.sub(r"[^0-9T:\- ]", "", x)  # remove weird chars like D, X, P, etc.
)
    ev["timestamp"] = pd.to_datetime(ev["timestamp"], errors="coerce", utc=True)
    ev = ev.dropna(subset=["user_id", "movie_id", "timestamp"])
    if "event_type" not in ev:
        ev["event_type"] = "watch"

    ev.to_parquet(out_dir / "events.parquet", index=False)
    if mv is not None:
        mv.to_parquet(out_dir / "movies.parquet", index=False)
    else:
        # minimal catalog from events if movies table missing
        ev[["movie_id"]].drop_duplicates().assign(title=lambda x: x["movie_id"], genres="Unknown")\
          .to_parquet(out_dir / "movies.parquet", index=False)

    print(f"[preprocess] wrote {out_dir}")
    return out_dir
