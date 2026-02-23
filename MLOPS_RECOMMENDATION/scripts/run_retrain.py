#!/usr/bin/env python3
"""
Run preprocess -> train -> evaluate with provenance tracking.
Copies artifacts into models/releases/<model_id>/, updates the registry,
and (optionally) promotes the new model. Supports lookback window filtering
to keep retraining times bounded.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

IGNORED_DIRTY_PATHS = {
    Path("movie_recommendation_data/models/baseline_metrics.json"),
    Path("movie_recommendation_data/models/model_registry.json"),
}

from movie_recommendation_data.pipeline.config import Paths
from movie_recommendation_data.pipeline.preprocess import run as preprocess_run
from movie_recommendation_data.pipeline import train as train_module
from movie_recommendation_data.pipeline.train import run as train_run
from movie_recommendation_data.pipeline.evaluate import run as evaluate_run
from movie_recommendation_data.models.registry import ModelRecord, ModelRegistry

LOG_DIR = REPO_ROOT / "logs" / "retrain"
LOG_DIR.mkdir(parents=True, exist_ok=True)


def _env_flag(name: str, default: str = "0") -> bool:
    """Return True when the environment variable is a truthy string."""
    value = os.getenv(name, default)
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _git_sha(repo: Path) -> tuple[str, bool]:
    try:
        sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return "unknown", False
    try:
        status = subprocess.check_output(
            ["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"],
            text=True,
        )
    except subprocess.CalledProcessError:
        return sha, True

    dirty = False
    for line in status.splitlines():
        if not line.strip():
            continue
        path_part = line[3:]
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1]
        rel = Path(path_part)
        if rel in IGNORED_DIRTY_PATHS:
            continue
        dirty = True
        break
    return sha, dirty


def _hash_file(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _rel(path: Path, base: Path) -> str:
    try:
        return str(path.relative_to(base))
    except ValueError:
        return str(path)


def _build_manifest(processed_dir: Path, repo_root: Path) -> Dict[str, Any]:
    manifest = {
        "processed_dir": _rel(processed_dir, repo_root),
        "files": [],
    }
    for name in ("events.parquet", "movies.parquet"):
        p = processed_dir / name
        if p.exists():
            manifest["files"].append({"path": _rel(p, repo_root), "sha256": _hash_file(p)})
    return manifest


def _load_eval_metrics(path: Path, attempts: int = 5, delay: float = 0.2) -> Dict[str, Any]:
    """Best-effort JSON reader that retries to avoid truncated copies."""
    last_exc: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if isinstance(payload, dict):
                metrics = payload.get("test_metrics", {})
                return metrics if isinstance(metrics, dict) else {}
            return {}
        except (json.JSONDecodeError, OSError) as exc:
            last_exc = exc
            time.sleep(delay * attempt)
    if last_exc:
        raise last_exc
    return {}


class Tee(io.TextIOBase):
    def __init__(self, *streams):
        self.streams = streams

    def write(self, data):
        for stream in self.streams:
            stream.write(data)
            stream.flush()
        return len(data)

    def flush(self):
        for stream in self.streams:
            stream.flush()


def _apply_lookback_window(processed_dir: Path, days: Optional[int]) -> Optional[Dict[str, Any]]:
    if not days or days <= 0:
        return None

    events_path = processed_dir / "events.parquet"
    if not events_path.exists():
        return None

    df = pd.read_parquet(events_path)
    if "timestamp" not in df:
        return None

    ts = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
    df = df.assign(timestamp=ts).dropna(subset=["timestamp"])
    if df.empty:
        return None

    end_ts = df["timestamp"].max()
    cutoff = end_ts - pd.Timedelta(days=days)
    filtered = df[df["timestamp"] >= cutoff]
    if filtered.empty:
        return None

    filtered.to_parquet(events_path, index=False)

    movies_path = processed_dir / "movies.parquet"
    if movies_path.exists() and "movie_id" in filtered:
        try:
            movies_df = pd.read_parquet(movies_path)
            keep = set(filtered["movie_id"].dropna().astype(str))
            if keep:
                if "movie_id" in movies_df:
                    movies_df = movies_df[movies_df["movie_id"].astype(str).isin(keep)]
                movies_df.to_parquet(movies_path, index=False)
        except Exception:
            pass

    return {
        "lookback_days": days,
        "window_start": filtered["timestamp"].min().isoformat(),
        "window_end": filtered["timestamp"].max().isoformat(),
        "events_kept": int(len(filtered)),
        "events_dropped": int(len(df) - len(filtered)),
        "cutoff_timestamp": cutoff.isoformat(),
    }


def _append_training_log(model_id: Optional[str], status: str, message: str) -> None:
    log_path = REPO_ROOT / "model_training.log"
    ts = datetime.now(timezone.utc).isoformat()
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"{ts} [{status}] {model_id or 'n/a'} - {message}\n")


def _metric_value(metrics: Dict[str, Any], key: str) -> Optional[float]:
    val = metrics.get(key)
    if isinstance(val, (int, float)):
        return float(val)
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _should_promote(registry: ModelRegistry, record: ModelRecord, *, force: bool, auto: bool) -> bool:
    if force:
        return True
    if not auto:
        return False
    if record.drift and record.drift.get("recommendation") == "error":
        return False

    current = registry.get_current()
    if not current:
        return True

    new_rmse = _metric_value(record.metrics, "rmse")
    current_rmse = _metric_value(current.get("metrics", {}), "rmse")

    if new_rmse is None or current_rmse is None:
        return True

    tolerance = 0.05
    return new_rmse <= current_rmse + tolerance


def perform_retraining(
    *,
    auto_promote: bool,
    force_promote: bool,
    note: Optional[str],
    lookback_days: Optional[int],
    ignore_drift_errors: bool,
) -> ModelRecord:
    paths = Paths()
    repo_root = paths.root.parent
    git_sha, git_dirty = _git_sha(repo_root)

    print("[retrain] Starting preprocess step…")
    processed_dir = preprocess_run(paths)

    window_meta = _apply_lookback_window(processed_dir, lookback_days)
    if window_meta:
        print(f"[retrain] Applied lookback window: {window_meta['window_start']} → {window_meta['window_end']} (kept {window_meta['events_kept']} events)")

    print("[retrain] Training model…")
    model_path = train_run(paths, processed_dir, allow_drift_errors=ignore_drift_errors)

    print("[retrain] Running offline evaluation…")
    eval_path = evaluate_run(paths, processed_dir, model_path, enabled=True)

    stamp = processed_dir.name.replace("run_", "")
    model_id = stamp if git_sha == "unknown" else f"{stamp}-{git_sha[:7]}"
    if git_dirty:
        model_id = f"{model_id}-dirty"

    releases_dir = paths.models_dir / "releases" / model_id
    releases_dir.mkdir(parents=True, exist_ok=True)

    release_model_path = releases_dir / Path(model_path).name
    shutil.copy2(model_path, release_model_path)

    metrics: Dict[str, Any] = {}
    try:
        metrics = _load_eval_metrics(Path(eval_path))
    except Exception as exc:
        print(f"[retrain] WARNING: Failed to parse evaluation report {eval_path}: {exc}")

    release_eval_path = releases_dir / Path(eval_path).name
    shutil.copy2(eval_path, release_eval_path)

    manifest = _build_manifest(processed_dir, repo_root)
    manifest_path = releases_dir / "data_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    drift_result = getattr(train_module, "LAST_DRIFT_RESULT", None)
    drift = None
    if drift_result:
        drift = {
            "has_drift": bool(drift_result.has_drift),
            "drift_score": float(drift_result.drift_score),
            "recommendation": drift_result.recommendation,
        }

    registry = ModelRegistry(paths.models_dir)
    record = ModelRecord(
        model_id=model_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        git_sha=git_sha,
        processed_path=_rel(processed_dir, repo_root),
        model_path=str(release_model_path),
        metrics_path=str(release_eval_path),
        metrics=metrics,
        drift=drift,
        notes=note,
        training_window=window_meta,
    )

    record_dict = registry.register(record)
    record = ModelRecord(**record_dict)

    promote = _should_promote(registry, record, force=force_promote, auto=auto_promote)
    if promote:
        registry.promote(record.model_id)
        record.auto_promoted = True
        registry.register(record)
        print(f"[retrain] Promoted model {record.model_id} to current.")
    else:
        print(f"[retrain] Model {record.model_id} registered as candidate.")

    return record


def main() -> None:
    parser = argparse.ArgumentParser(description="Run preprocessing + training + evaluation with provenance tracking.")
    parser.add_argument("--no-auto-promote", action="store_true", help="Register the model but keep it as candidate.")
    parser.add_argument("--force-promote", action="store_true", help="Promote regardless of RMSE comparison.")
    parser.add_argument("--note", default=None, help="Optional note stored alongside the registry entry.")
    parser.add_argument("--lookback-days", type=float, default=float(os.getenv("LOOKBACK_DAYS", "3")),
                        help="Only keep this many days of events before training (default: 3). Use 0 to disable. Accepts floats (e.g., 0.25 ≈ 6 hours).")
    parser.set_defaults(ignore_drift_errors=_env_flag("IGNORE_DRIFT_ERRORS", "0"))
    parser.add_argument("--ignore-drift-errors", dest="ignore_drift_errors", action="store_true",
                        help="Proceed with training even if drift detection recommends 'error'. Use with caution.")
    parser.add_argument("--enforce-drift-errors", dest="ignore_drift_errors", action="store_false",
                        help="Abort training when drift detection returns 'error' (default behaviour).")
    args = parser.parse_args()

    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    tmp_log = LOG_DIR / f"run_{run_stamp}.log"

    record: Optional[ModelRecord] = None
    exit_code = 0
    try:
        with open(tmp_log, "w", encoding="utf-8") as log_file:
            tee_out = Tee(sys.stdout, log_file)
            tee_err = Tee(sys.stderr, log_file)
            with redirect_stdout(tee_out), redirect_stderr(tee_err):
                record = perform_retraining(
                    auto_promote=not args.no_auto_promote,
                    force_promote=args.force_promote,
                    note=args.note,
                    lookback_days=args.lookback_days,
                    ignore_drift_errors=args.ignore_drift_errors,
                )
    except Exception as exc:
        exit_code = 1
        print(f"[retrain] ERROR: {exc}")
        _append_training_log(None, "ERROR", str(exc))
    finally:
        final_name = (record.model_id if record else f"failed_{run_stamp}") + ".log"
        final_path = LOG_DIR / final_name
        if tmp_log.exists():
            tmp_log.rename(final_path)
        if record:
            _append_training_log(record.model_id, "SUCCESS", f"auto_promoted={record.auto_promoted}")

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
