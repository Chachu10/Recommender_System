#!/usr/bin/env python3
# serve.py — Flask API to serve movie recommendations
# - Uses trained models for known users
# - For cold start, builds in-memory global and segment popularity from existing SQLite tables (no new tables, no files)
# - Returns plain-text CSV (up to 20 items)
# - Deterministic, per-user-different cold-start via hash-based rotation/stride

import os
import sys
import time
import json
import sqlite3
import argparse
import hashlib
import logging
import threading
from pathlib import Path
from functools import lru_cache
from numbers import Integral
from flask import Flask, Response, request, jsonify

# ────────────────────────────────────────────────────────────────────────────────
# Prometheus (availability & latency)
# ────────────────────────────────────────────────────────────────────────────────
from prometheus_client import (
    Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST
)

REQUEST_COUNT = Counter('request_count_total', 'Total number of recommendation requests')
ERROR_COUNT   = Counter('error_count_total',   'Total number of failed recommendation requests')
LATENCY       = Histogram('request_latency_seconds', 'Request latency in seconds')
UPTIME_GAUGE  = Gauge('uptime_seconds', 'Service uptime in seconds')

_service_start_time = time.time()
def _start_uptime_updater():
    def loop():
        while True:
            try:
                UPTIME_GAUGE.set(time.time() - _service_start_time)
            except Exception:
                pass
            time.sleep(5)
    threading.Thread(target=loop, daemon=True).start()

_start_uptime_updater()  # start on import so it works with gunicorn


# ────────────────────────────────────────────────────────────────────────────────
# Paths & Config
# ────────────────────────────────────────────────────────────────────────────────
ROOT_DIR = Path(__file__).resolve().parent 
REPO_ROOT = ROOT_DIR.parent
sys.path.append(str(ROOT_DIR / "models"))  # import models/*
from matrix_factorization.model import MatrixFactorizationModel
from hybrid.model import HybridModel

DEFAULT_MODEL = os.environ.get("MODEL", "hybrid")  # "hybrid" or "mf"
MODELS_DIR = Path(os.environ.get("MODELS_DIR", ROOT_DIR / "models"))
REGISTRY_PATH = MODELS_DIR / "model_registry.json"
CURRENT_MODEL_FILE = MODELS_DIR / "current_model.txt"

# A/B: allow explicit version selection via env var (e.g., MODEL_VERSION=20251113-abc1234)
MODEL_VERSION_OVERRIDE = os.environ.get("MODEL_VERSION", None)

TIME_BUDGET_SEC = float(os.environ.get("TIME_BUDGET_SEC", "0.6"))  # soft budget
TOP_GLOBAL_LIMIT = int(os.environ.get("TOP_GLOBAL_LIMIT", "200"))

EVAL_LOG_PATH = REPO_ROOT / "model_evaluation.log"  # structured log for telemetry + audits
EVAL_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
REC_LOGGER = logging.getLogger("serve.recommendations")
if not REC_LOGGER.handlers:
    handler = logging.FileHandler(EVAL_LOG_PATH)
    handler.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
    REC_LOGGER.addHandler(handler)
REC_LOGGER.setLevel(logging.INFO)
REC_LOGGER.propagate = False

CURRENT_MODEL_ID: str | None = None  # cached pointer so every handler can emit model_id quickly


def _resolve_path(raw_path: str) -> Path:
    path = Path(raw_path)
    if path.exists():
        return path
    for base in (ROOT_DIR, REPO_ROOT):
        candidate = base / raw_path
        if candidate.exists():
            return candidate
    return path

def _registry_record(model_id: str) -> dict | None:
    if not REGISTRY_PATH.exists():
        return None
    try:
        with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        for rec in data.get("models", []):
            if rec.get("model_id") == model_id:
                return rec
    except Exception:
        return None
    return None

def _resolve_model_artifact() -> tuple[str | None, Path]:
    """Return (model_id, pickle_path) selected by MODEL_VERSION or current_model.txt."""
    default_path = MODELS_DIR / "matrix_factorization_model.pkl"

    # A/B explicit override first
    if MODEL_VERSION_OVERRIDE:
        model_id = MODEL_VERSION_OVERRIDE
        rec = _registry_record(model_id)
        if rec:
            path = _resolve_path(rec.get("model_path", ""))
            if path.exists():
                return model_id, path
        candidate = MODELS_DIR / "releases" / model_id / "matrix_factorization_model.pkl"
        if candidate.exists():
            return model_id, candidate
        print(f"[serve] WARNING: MODEL_VERSION={model_id} not found, using default")

    # Fallback: pointer file
    if not CURRENT_MODEL_FILE.exists():
        return None, default_path
    try:
        model_id = CURRENT_MODEL_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        return None, default_path
    if not model_id:
        return None, default_path

    rec = _registry_record(model_id)
    if rec:
        path = _resolve_path(rec.get("model_path", ""))
        if path.exists():
            return model_id, path

    candidate = MODELS_DIR / "releases" / model_id / "matrix_factorization_model.pkl"
    return model_id, (candidate if candidate.exists() else default_path)

def _active_model_id() -> str:
    return CURRENT_MODEL_ID or DEFAULT_MODEL  # fall back to config default if pointer missing

# Likely SQLite locations
CANDIDATE_DBS = [
    ROOT_DIR / "data/collected" / "movie_data.db",
    ROOT_DIR / "../data/collected" / "movie_data.db",
    ROOT_DIR / "../collected data" / "movie_data.db",
    Path.cwd() / "collected data" / "movie_data.db",
    Path.cwd() / "../collected data" / "movie_data.db",
]

# ────────────────────────────────────────────────────────────────────────────────
# Globals (filled at startup)
# ────────────────────────────────────────────────────────────────────────────────
hybrid_model = None
mf_model = None
db_path: Path | None = None

# Cold-start caches (in-memory, no files)
global_top: list[str] = []                 # overall popular movie_ids
user_segments: dict[str, str] = {}         # user_id(str) -> "ageBucket|gender|occupation"
segment_top: dict[str, list[str]] = {}     # segment_key -> list of movie_ids (popularity)
MODEL_STATE_LOCK = threading.Lock()
CURRENT_MODEL_PATH: Path | None = None
# ────────────────────────────────────────────────────────────────────────────────
# DB helpers
# ────────────────────────────────────────────────────────────────────────────────
def _find_db_path() -> Path | None:
    for p in CANDIDATE_DBS:
        if p.exists():
            return p
    return None

def _age_bucket(age):
    try:
        a = int(age)
    except Exception:
        return "UNK"
    if a <= 18: return "<=18"
    if a <= 25: return "19-25"
    if a <= 35: return "26-35"
    if a <= 50: return "36-50"
    return "51+"

def _build_global_top(con: sqlite3.Connection, limit: int) -> list[str]:
    cur = con.cursor()
    cur.execute("""
        SELECT movie_id, COUNT(*) AS cnt
        FROM events
        WHERE movie_id IS NOT NULL
          AND event_type IN ('watch','rating')
        GROUP BY movie_id
        ORDER BY cnt DESC
        LIMIT ?;
    """, (limit,))
    rows = cur.fetchall()
    out, seen = [], set()
    for mid, _ in rows:
        if mid and mid not in seen:
            out.append(mid); seen.add(mid)
    return out

def _load_user_segments(con: sqlite3.Connection) -> dict[str, str]:
    cur = con.cursor()
    try:
        cur.execute("SELECT user_id, age, gender, occupation FROM users;")
    except Exception:
        return {}
    mapping = {}
    for uid, age, gender, occ in cur.fetchall():
        if not uid:
            continue
        seg = f"{_age_bucket(age)}|{(gender or 'UNK').strip()}|{(occ or 'UNK').strip()}"
        mapping[str(uid)] = seg
    return mapping

def _build_segment_top(con: sqlite3.Connection, user_segments: dict[str,str], global_list: list[str]) -> dict[str, list[str]]:
    if not user_segments:
        return {}
    seg_counts: dict[str, int] = {}
    for seg in user_segments.values():
        seg_counts[seg] = seg_counts.get(seg, 0) + 1

    MIN_USERS = 25
    heavy_segments = {s for s, c in seg_counts.items() if c >= MIN_USERS}
    if not heavy_segments:
        return {}

    cur = con.cursor()
    cur.execute("DROP TABLE IF EXISTS temp_user_seg;")
    cur.execute("CREATE TEMP TABLE temp_user_seg (user_id TEXT PRIMARY KEY, segment TEXT);")
    cur.executemany("INSERT INTO temp_user_seg (user_id, segment) VALUES (?, ?);",
                    [(u, user_segments[u]) for u in user_segments])

    seg_top: dict[str, list[str]] = {}
    for seg in heavy_segments:
        cur.execute("""
            SELECT e.movie_id, COUNT(*) AS cnt
            FROM events e
            JOIN temp_user_seg s ON s.user_id = e.user_id
            WHERE s.segment = ?
              AND e.movie_id IS NOT NULL
              AND e.event_type IN ('watch','rating')
            GROUP BY e.movie_id
            ORDER BY cnt DESC
            LIMIT 200;
        """, (seg,))
        rows = cur.fetchall()
        lst = [mid for (mid, _) in rows if mid]
        if len(lst) < 50:
            take = lst
            fill = [m for m in global_list if m not in set(take)]
            lst = (take + fill)[:200]
        seg_top[seg] = lst

    cur.execute("DROP TABLE IF EXISTS temp_user_seg;")
    return seg_top

# ────────────────────────────────────────────────────────────────────────────────
# Cold-start helpers
# ────────────────────────────────────────────────────────────────────────────────
def _stable_hash(s: str) -> int:
    return int(hashlib.md5(s.encode("utf-8")).hexdigest(), 16)

def _rotate_stride_pick(lst: list[str], user_id: str, k: int) -> list[str]:
    if not lst:
        return []
    n = len(lst)
    h = _stable_hash(user_id)
    start = h % n
    stride = (h // max(1, n)) % 7 + 1
    out, seen = [], set()
    idx = start
    while len(out) < k and len(seen) < n:
        m = lst[idx]
        if m not in seen:
            out.append(m); seen.add(m)
        idx = (idx + stride) % n
    return out[:k]

def _cold_start_for_user(user_id: str, k: int) -> list[str]:
    seg_key = user_segments.get(str(user_id))
    base = segment_top.get(seg_key) if seg_key in segment_top else None
    if base and len(base) >= 10:
        return _rotate_stride_pick(base, str(user_id), k)
    return _rotate_stride_pick(global_top, str(user_id), k)

# ────────────────────────────────────────────────────────────────────────────────
# Model loading
# ────────────────────────────────────────────────────────────────────────────────
def _normalize_user_id_for_model(model, user_id: str):
    try:
        enc = getattr(model, "user_encoder", None)
        if enc:
            any_key = next(iter(enc.keys()))
            if isinstance(any_key, Integral) and str(user_id).isdigit():
                return int(user_id)
    except Exception:
        pass
    return user_id

def _is_known_user(model, uid) -> bool:
    try:
        enc = getattr(model, "user_encoder", None)
        return bool(enc) and (uid in enc)
    except Exception:
        return False

def load_everything():
    global hybrid_model, mf_model, db_path, global_top, user_segments, segment_top
    global CURRENT_MODEL_ID, CURRENT_MODEL_PATH

    with MODEL_STATE_LOCK:
        db_path = _find_db_path()
        if db_path is None:
            print("[serve] WARNING: SQLite movie_data.db not found. Cold-start will be empty.")
        else:
            try:
                con = sqlite3.connect(str(db_path))
                global_top = _build_global_top(con, TOP_GLOBAL_LIMIT)
                user_segments = _load_user_segments(con)
                segment_top = _build_segment_top(con, user_segments, global_top)
                con.close()
            except Exception as e:
                print(f"[serve] WARNING: Failed to build cold-start from DB: {e}")
                global_top, user_segments, segment_top = [], {}, {}

        # Load trained models (registry + A/B override)
        model_id, artifact_path = _resolve_model_artifact()
        CURRENT_MODEL_ID = model_id
        CURRENT_MODEL_PATH = artifact_path

        try:
            mf = MatrixFactorizationModel()
            mf.load(artifact_path)
            mf_model = mf
            src = artifact_path.name if artifact_path.parent == MODELS_DIR else str(artifact_path)
            print(f"[serve] MatrixFactorizationModel loaded from {src} (model_id={CURRENT_MODEL_ID or 'legacy'}).")
        except Exception as e:
            print(f"[serve] MF model load failed: {e}")
            mf_model = None

        try:
            hy = HybridModel()
            hy.load(MODELS_DIR / "hybrid_model.pkl")
            hybrid_model = hy
            print("[serve] HybridModel loaded.")
        except Exception as e:
            print(f"[serve] Hybrid model load failed: {e}")
            hybrid_model = None

        print(f"[serve] Cold-start caches — global_top: {len(global_top)}, users with segment: {len(user_segments)}, segments: {len(segment_top)}")

def reload_model_if_changed(force: bool = False) -> dict:
    """
    Reload the MF model if current_model.txt / registry now point to a different artifact.
    Returns a small dict with info on what happened.
    """
    global mf_model, CURRENT_MODEL_ID, CURRENT_MODEL_PATH

    with MODEL_STATE_LOCK:
        # Re-resolve target artifact
        new_model_id, new_artifact_path = _resolve_model_artifact()

        # If nothing changed and not forced, skip reload
        if (
            not force
            and CURRENT_MODEL_ID == new_model_id
            and CURRENT_MODEL_PATH is not None
            and CURRENT_MODEL_PATH == new_artifact_path
        ):
            return {
                "reloaded": False,
                "reason": "no_change",
                "model_id": CURRENT_MODEL_ID,
                "artifact_path": str(CURRENT_MODEL_PATH),
            }

        # Try loading new model before swapping
        mf = MatrixFactorizationModel()
        mf.load(new_artifact_path)

        # Swap in the new model atomically
        mf_model = mf
        CURRENT_MODEL_ID = new_model_id
        CURRENT_MODEL_PATH = new_artifact_path

        # Clear recommendation cache so future calls use the new model
        try:
            _recommend_cached.cache_clear()
        except Exception:
            pass

        print(f"[serve] Reloaded MF model from {new_artifact_path} (model_id={CURRENT_MODEL_ID or 'legacy'}).")
        return {
            "reloaded": True,
            "reason": "updated",
            "model_id": CURRENT_MODEL_ID,
            "artifact_path": str(CURRENT_MODEL_PATH),
        }

load_everything()

def _choose_model():
    if DEFAULT_MODEL == "hybrid" and hybrid_model:
        return hybrid_model
    if DEFAULT_MODEL == "mf" and mf_model:
        return mf_model
    return hybrid_model or mf_model

# ────────────────────────────────────────────────────────────────────────────────
# Fast path (cached)
# ────────────────────────────────────────────────────────────────────────────────
@lru_cache(maxsize=50000)
def _recommend_cached(user_id: str, topk: int) -> str:
    model = _choose_model()

    # No model → cold-start only
    if not model:
        return ",".join(_cold_start_for_user(user_id, topk))

    uid = _normalize_user_id_for_model(model, user_id)

    # Unknown to model → cold-start
    if not _is_known_user(model, uid):
        return ",".join(_cold_start_for_user(user_id, topk))

    # Known user → model recommend, then (if short) top up with cold-start
    start = time.perf_counter()
    try:
        recs = model.recommend(uid, n_recommendations=topk) or []
    except Exception:
        recs = []

    if len(recs) < topk:
        filler = [m for m in _cold_start_for_user(user_id, topk) if m not in set(recs)]
        recs = list(map(str, recs)) + filler[:(topk - len(recs))]
    else:
        recs = [str(x) for x in recs[:topk]]

    _ = time.perf_counter() - start  # observed latency (unused)
    return ",".join(recs)

# ────────────────────────────────────────────────────────────────────────────────
# Flask app + endpoints
# ────────────────────────────────────────────────────────────────────────────────
app = Flask(__name__)

@app.get("/health")
def health():
    return Response(f"ok model={_active_model_id()}", mimetype="text/plain")

@app.get("/healthz")
def healthz():
    uptime = time.time() - _service_start_time
    UPTIME_GAUGE.set(uptime)
    return {
        "status": "ok",
        "uptime_seconds": round(uptime, 2),
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    }, 200

@app.get("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}

@app.get("/recommend/<user_id>")
@LATENCY.time()
def recommend(user_id: str):
    REQUEST_COUNT.inc()
    try:
        k = request.args.get("count", default=20, type=int)
    except Exception:
        k = 20
    k = max(1, min(int(k), 20))

    start = time.perf_counter()
    try:
        line = _recommend_cached(user_id, k)
        latency_ms = (time.perf_counter() - start) * 1000
        resp = Response(line, mimetype="text/plain", status=200)
        model_id = _active_model_id()
        resp.headers["X-Model-ID"] = model_id
        REC_LOGGER.info(
            "model_id=%s user_id=%s k=%s latency_ms=%.2f recs=%s",
            model_id, user_id, k, latency_ms, line,
        )
        return resp
    except Exception:
        # AVAILABILITY FIRST: never 500; serve cold-start list
        ERROR_COUNT.inc()
        base = global_top or []
        line = ",".join(base[:k])
        REC_LOGGER.warning(
            "model_id=%s user_id=%s k=%s latency_ms=%.2f fallback_rec=%s",
            _active_model_id(), user_id, k, (time.perf_counter() - start) * 1000, line,
        )
        resp = Response(line, mimetype="text/plain", status=200)
        resp.headers["X-Model-ID"] = _active_model_id()
        return resp

@app.post("/admin/reload-model")
def admin_reload_model():
    """
    Admin endpoint to reload the MF model if the registry/current_model.txt changed.
    Usage:
      POST /admin/reload-model
      POST /admin/reload-model?force=1
    """
    try:
        force = False
        # allow ?force=1 or JSON {"force": true}
        if request.args.get("force") in {"1", "true", "yes", "on"}:
            force = True
        if request.is_json:
            body = request.get_json(silent=True) or {}
            if str(body.get("force", "")).lower() in {"1", "true", "yes", "on"}:
                force = True

        info = reload_model_if_changed(force=force)
        info["active_model_id"] = _active_model_id()
        return jsonify(info), 200
    except Exception as e:
        ERROR_COUNT.inc()
        return jsonify({"reloaded": False, "error": str(e)}), 500


# ────────────────────────────────────────────────────────────────────────────────
# Entry
# ────────────────────────────────────────────────────────────────────────────────
def parse_args():
    p = argparse.ArgumentParser(description="Serve movie recommendations")
    p.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8082")))
    return p.parse_args()

def _uptime_loop():
    # keep uptime gauge fresh for /metrics scrapes even if /healthz not hit
    while True:
        try:
            UPTIME_GAUGE.set(time.time() - _service_start_time)
        except Exception:
            pass
        time.sleep(5)

if __name__ == "__main__":
    args = parse_args()
    print(f"[serve] Backend starting on {args.host}:{args.port}")
    app.run(host=args.host, port=args.port, threaded=True)
