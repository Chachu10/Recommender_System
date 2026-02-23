#!/usr/bin/env python3
"""
monitor.py

Telemetry + online evaluation + Prometheus metrics.

Features:
- Reuses a single Kafka consumer (and optional SSH tunnel).
- Every N minutes:
    * Consumes for M seconds from Kafka topic.
    * Parses recommendation/watch/rating logs.
    * Writes:
        - data/telemetry/logs/YYYY-MM-DD.log
        - data/telemetry/events/YYYY-MM-DD.jsonl
    * Runs online evaluation over recent telemetry files:
        - HitRate@K (watch)
        - AverageRating@K (rating)
    * Exposes metrics via Prometheus HTTP server:
        - telemetry_events_total{event_type}
        - telemetry_last_window_timestamp
        - telemetry_last_window_duration_seconds
        - telemetry_online_hitrate_watch
        - telemetry_online_average_rating_k
"""

import os
import re
import json
import time
import logging
import subprocess
import hashlib
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List, Tuple
from collections import defaultdict, deque
from dataclasses import dataclass
import pandas as pd
import numpy as np

from kafka import KafkaConsumer
from prometheus_client import (
    Counter,
    Gauge,
    start_http_server,
)

# ────────────────────────────────────────────────────────────────────────────────
# Paths / global config
# ────────────────────────────────────────────────────────────────────────────────

ROOT_DIR = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT_DIR / "config.json"

TELEMETRY_DIR = ROOT_DIR / "data" / "telemetry"
EVENTS_DIR = TELEMETRY_DIR / "events"
LOGS_DIR = TELEMETRY_DIR / "logs"
for d in (EVENTS_DIR, LOGS_DIR):
    d.mkdir(parents=True, exist_ok=True)

REPORTS_DIR = ROOT_DIR / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

MODELS_DIR = Path(os.environ.get("MODELS_DIR", ROOT_DIR / "models"))
MODEL_POINTER = MODELS_DIR / "current_model.txt"
_MODEL_CACHE = {"value": "legacy", "ts": 0.0}

DRIFT_BASELINE_PATH = TELEMETRY_DIR/ "baseline_metrics.json"
DRIFT_REPORTS_DIR = REPORTS_DIR / "drift" 
DRIFT_REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# ────────────────────────────────────────────────────────────────────────────────
# Prometheus metrics
# ────────────────────────────────────────────────────────────────────────────────

TELEMETRY_EVENTS_TOTAL = Counter(
    "telemetry_events_total",
    "Total telemetry events processed, by type",
    ["event_type"],
)

TELEMETRY_LAST_WINDOW_TS = Gauge(
    "telemetry_last_window_timestamp",
    "Unix timestamp when the last telemetry window ended",
)

TELEMETRY_LAST_WINDOW_DURATION = Gauge(
    "telemetry_last_window_duration_seconds",
    "Duration of the last telemetry window (seconds)",
)

TELEMETRY_ONLINE_HITRATE = Gauge(
    "telemetry_online_hitrate_watch",
    "Online HitRate@K (watch) from telemetry evaluation",
)

TELEMETRY_ONLINE_AVG_RATING = Gauge(
    "telemetry_online_average_rating_k",
    "Online AverageRating@K from telemetry evaluation",
)

TELEMETRY_RECOMMENDATION_STATUS = Counter(
    "telemetry_recommendation_status_total",
    "Recommendation requests by HTTP status code and class",
    ["status", "status_class"],  # e.g. status="200", status_class="2xx"
)

TELEMETRY_REC_TOTAL = Counter(
    "telemetry_recommendation_events_total",
    "Total recommendation events seen in telemetry",
    ["model_id"],
)

TELEMETRY_REC_WATCH_HITS = Counter(
    "telemetry_recommendation_watch_hits_total",
    "Recommendation events where at least one recommended movie was later watched "
    "within the matching window",
    ["model_id"],
)

TELEMETRY_REC_RATING_SUM = Counter(
    "telemetry_recommendation_rating_sum",
    "Sum of rating values for movies that were recommended and later rated",
    ["model_id"],
)

TELEMETRY_REC_RATING_COUNT = Counter(
    "telemetry_recommendation_rating_count",
    "Count of ratings for movies that were recommended and later rated",
    ["model_id"],
)

TELEMETRY_DRIFT_SCORE = Gauge(
    "telemetry_drift_overall_score",
    "Overall data drift score between current telemetry and baseline (0-1)",
)

TELEMETRY_DRIFT_FLAG = Gauge(
    "telemetry_drift_flag",
    "1 if drift detected above threshold, 0 otherwise",
)

TELEMETRY_DRIFT_QUALITY = Gauge(
    "telemetry_drift_data_quality_score",
    "Data quality score (0-1) for current telemetry window",
)

TELEMETRY_DRIFT_RECOMMENDATION = Gauge(
    "telemetry_drift_recommendation_code",
    "Recommendation from drift detector: 0=proceed, 1=warning, 2=error",
)

AB_TEST_ENABLED = os.environ.get("AB_TEST_ENABLED", "false").lower() == "true"
AB_TEST_SPLIT = float(os.environ.get("AB_TEST_SPLIT", "0.5"))
AB_GROUP_A_TAG = os.environ.get("AB_GROUP_A_TAG", "control")
AB_GROUP_B_TAG = os.environ.get("AB_GROUP_B_TAG", "treatment")

def _ab_group_for_user(user_id: str) -> str:
    """Deterministically assign user to control/treatment like the load balancer."""
    h = int(hashlib.md5(user_id.encode("utf-8")).hexdigest(), 16)
    threshold = int(AB_TEST_SPLIT * 10000)
    return AB_GROUP_B_TAG if (h % 10000) < threshold else AB_GROUP_A_TAG

# ────────────────────────────────────────────────────────────────────────────────
# Model ID helper (for telemetry metadata)
# ────────────────────────────────────────────────────────────────────────────────

def _current_model_id(refresh_seconds: int = 10) -> str:
    now = time.time()
    if now - _MODEL_CACHE["ts"] > refresh_seconds:
        try:
            val = MODEL_POINTER.read_text(encoding="utf-8").strip() or "legacy"
        except Exception:
            val = "legacy"
        _MODEL_CACHE["value"] = val
        _MODEL_CACHE["ts"] = now
    return _MODEL_CACHE["value"]


# ────────────────────────────────────────────────────────────────────────────────
# Config + filesystem helpers
# ────────────────────────────────────────────────────────────────────────────────


def _load_config() -> Dict[str, Any]:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _day_paths() -> Tuple[Path, Path]:
    day = datetime.now().strftime("%Y-%m-%d")
    return (LOGS_DIR / f"{day}.log", EVENTS_DIR / f"{day}.jsonl")


def _setup_logger(day_log: Path) -> logging.Logger:
    logger = logging.getLogger("telemetry")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.handlers.clear()

    fh = logging.FileHandler(day_log)
    sh = logging.StreamHandler()
    fmt = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    fh.setFormatter(fmt)
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)

    # Make kafka-python chatty enough to confirm broker connects
    logging.getLogger("kafka").setLevel(logging.INFO)
    logging.getLogger("kafka.conn").setLevel(logging.INFO)
    return logger


def _append_jsonl(day_jsonl: Path, obj: dict):
    with open(day_jsonl, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj) + "\n")


# ────────────────────────────────────────────────────────────────────────────────
# Line parsers (Kafka messages → structured events)
# ────────────────────────────────────────────────────────────────────────────────

RE_REC = re.compile(
    r"""^
    (?P<ts>[^,]+),                     # timestamp
    (?P<user_id>[^,]+),                # user_id
    \s*recommendation\ request\ [^,]+, # 'recommendation request <server>,'
    \s*status\s+(?P<status>\d+),       # 'status 200,'
    \s*result:\s+(?P<recs>.+?),\s+     # 'result: m1, m2, ... ,'
    (?P<ms>\d+)\s*ms$                  # '74 ms'
    """,
    re.VERBOSE | re.IGNORECASE,
)
RE_WATCH = re.compile(r"^(.+?),([^,]+),GET /data/m/([^/]+)/(\d+)\.mpg")
RE_RATE = re.compile(r"^(.+?),([^,]+),GET /rate/([^=]+)=(\d+)")


def _parse_line(line: str) -> Optional[dict]:
    line = line.strip()
    if not line:
        return None

    # Split out timestamp and user_id; everything else stays in "rest"
    parts = line.split(",", 2)
    if len(parts) < 3:
        return None

    ts, user_id, rest = parts[0].strip(), parts[1].strip(), parts[2].strip()

    # ─────────────────────────────────────────────────────────
    # 1) Recommendation events
    # ─────────────────────────────────────────────────────────
    if "recommendation request" in rest:
        # status <code>
        m_status = re.search(r"status\s+(\d+)", rest, re.IGNORECASE)
        status = int(m_status.group(1)) if m_status else 0

        # response time: "<ms> ms" somewhere near the end
        m_ms = re.search(r"(\d+)\s*ms\b", rest)
        resp_ms = int(m_ms.group(1)) if m_ms else 0

        # Everything after "result:" is the movie list + maybe ", <ms> ms"
        recs_part = ""
        m_recs = re.search(r"result:\s*(.*)", rest, re.IGNORECASE)
        if m_recs:
            recs_part = m_recs.group(1)
            # strip trailing ", <ms> ms" or similar
            recs_part = re.sub(r",\s*\d+\s*ms.*$", "", recs_part).strip()

        # Split by comma into individual movie_ids / error strings
        movie_ids = [x.strip() for x in recs_part.split(",") if x.strip()]

        group_or_model = _current_model_id()
        if AB_TEST_ENABLED:
            group_or_model = _ab_group_for_user(user_id)

        return {
            "type": "recommendation",
            "ts": ts,
            "user_id": user_id,
            "status": status,
            "movies": movie_ids,
            "response_time_ms": resp_ms,
            "model_id": group_or_model,  # will be "control"/"treatment" when AB is on
        }


    # ─────────────────────────────────────────────────────────
    # 2) Watch events: GET /data/m/<movie_id>/<minute>.mpg
    # ─────────────────────────────────────────────────────────
    m_watch = re.search(r"GET\s+/data/m/([^/]+)/(\d+)\.mpg", rest)
    if not m_watch:
        # sometimes it might be POST, be tolerant:
        m_watch = re.search(r"(?:GET|POST)\s+/data/m/([^/]+)/(\d+)\.mpg", rest)

    if m_watch:
        movie_id, minute = m_watch.group(1), int(m_watch.group(2))
        return {
            "type": "watch",
            "ts": ts,
            "user_id": user_id,
            "movie_id": movie_id,
            "minute": minute,
        }

    # ─────────────────────────────────────────────────────────
    # 3) Rating events: GET /rate/<movie_id>=<rating>
    # ─────────────────────────────────────────────────────────
    m_rate = re.search(r"(?:GET|POST)\s+/rate/([^=]+)=(\d+)", rest)
    if m_rate:
        movie_id, rating = m_rate.group(1), int(m_rate.group(2))
        return {
            "type": "rating",
            "ts": ts,
            "user_id": user_id,
            "movie_id": movie_id,
            "rating": rating,
        }

    # Anything else → unknown
    return None


# ────────────────────────────────────────────────────────────────────────────────
# Evaluation helpers (from telemetry_eval)
# ────────────────────────────────────────────────────────────────────────────────

def _parse_ts(ts: str) -> datetime:
    ts = ts.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(ts, fmt)
        except Exception:
            continue
    try:
        return datetime.fromisoformat(ts.replace("Z", ""))
    except Exception:
        return datetime.utcnow()


def _iter_events(files: List[Path]):
    """Iterate through telemetry JSONL files."""
    for path in files:
        if not path.exists():
            continue
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue


def evaluate(days_back: int = 2, window_minutes: int = 30, K: int = 20) -> Dict[str, Any]:
    """
    Evaluate online telemetry for HitRate@K (watch) and AvgRating@K.
    Side-effect: writes a JSON report into reports/telemetry_eval_<timestamp>.json
    """
    files = sorted(EVENTS_DIR.glob("*.jsonl"))[-max(1, days_back):]
    lookback = timedelta(minutes=window_minutes)

    # Track recommendations per user: ts, rec_list, model_id
    rec_buffer: Dict[str, deque[Tuple[datetime, List[str], str]]] = defaultdict(
        lambda: deque(maxlen=5)
    )

    total_recs = 0
    hit_watch = 0
    matched_ratings: List[float] = []
    rated_movie_ids = set()

    model_stats: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "total": 0,
            "hit_watch": 0,
            "ratings": [],
            "rated_ids": set(),
        }
    )

    for evt in _iter_events(files):
        etype = evt.get("type")
        user = str(evt.get("user_id", "")).strip()
        if not user:
            continue
        ts = _parse_ts(evt.get("ts", ""))

        if etype == "recommendation":
            recs = [str(x) for x in evt.get("movies", [])][:K]
            if not recs:
                continue
            model_id = str(evt.get("model_id", "unknown")).strip() or "unknown"
            rec_buffer[user].append((ts, recs, model_id))
            total_recs += 1
            model_stats[model_id]["total"] += 1

        elif etype in ("watch", "rating"):
            movie_id = str(evt.get("movie_id", "")).strip()
            if not movie_id or user not in rec_buffer:
                continue

            for r_ts, r_list, r_model_id in reversed(rec_buffer[user]):
                if ts >= r_ts and (ts - r_ts) <= lookback:
                    if etype == "watch" and movie_id in r_list:
                        hit_watch += 1
                        model_stats[r_model_id]["hit_watch"] += 1
                    elif etype == "rating" and movie_id in r_list:
                        rated_movie_ids.add(movie_id)
                        model_stats[r_model_id]["rated_ids"].add(movie_id)
                        if "rating" in evt:
                            try:
                                rating_val = float(evt["rating"])
                                matched_ratings.append(rating_val)
                                model_stats[r_model_id]["ratings"].append(rating_val)
                            except Exception:
                                pass
                    break

    hitrate_watch = round(hit_watch / total_recs, 6) if total_recs else None
    avg_rating = (
        round(sum(matched_ratings) / len(matched_ratings), 4)
        if matched_ratings
        else None
    )

    per_model: Dict[str, Dict[str, Any]] = {}
    for mid, stats in model_stats.items():
        total = stats["total"]
        ratings = stats["ratings"]
        per_model[mid] = {
            "total_recommendations": total,
            "hit_watch_events": stats["hit_watch"],
            "HitRate@K_watch": round(stats["hit_watch"] / total, 6) if total else None,
            "AverageRating@K": (
                round(sum(ratings) / len(ratings), 4) if ratings else None
            ),
            "rated_recommended_movies": len(stats["rated_ids"]),
        }

    result = {
        "days_back": days_back,
        "window_minutes": window_minutes,
        "K": K,
        "total_recommendations": total_recs,
        "hit_watch_events": hit_watch,
        "rated_recommended_movies": len(rated_movie_ids),
        "matched_ratings_count": len(matched_ratings),
        "HitRate@K_watch": hitrate_watch,
        "AverageRating@K": avg_rating,
        "files_used": [str(f) for f in files],
        "per_model": per_model,
        "timestamp": datetime.utcnow().isoformat(timespec="seconds") + "Z",
    }

    out_file = REPORTS_DIR / f"telemetry_eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    print("\n=== Online Evaluation Summary ===")
    print(f"Files analyzed: {len(files)}")
    print(f"ΔT: {window_minutes} min   |   K: {K}")
    print(f"Recommendation events: {total_recs}")
    print(f"HitRate@K (watch):  {hitrate_watch}")
    print(f"Avg Rating@K:       {avg_rating}")
    print(f"Rated recommended movies: {len(rated_movie_ids)}")
    if per_model:
        print("Per-model metrics:")
        for mid, stats in per_model.items():
            print(
                f"  - {mid}: HitRate={stats['HitRate@K_watch']} "
                f"AvgRating={stats['AverageRating@K']} "
                f"Recs={stats['total_recommendations']}"
            )
    print(f"Report saved to: {out_file}\n")

    return result



@dataclass
class DriftMetrics:
    """Metrics for detecting data drift"""
    user_count: int
    movie_count: int
    event_count: int
    avg_rating: float
    rating_distribution: Dict[str, int]
    event_type_distribution: Dict[str, int]
    timestamp_range: Tuple[str, str]
    data_quality_score: float

@dataclass
class DriftResult:
    """Result of drift detection analysis"""
    has_drift: bool
    drift_score: float
    drift_details: Dict[str, Any]
    recommendation: str  # "proceed", "warning", "error"

class DataDriftDetector:
    """Detects data drift between current and baseline datasets"""
    
    def __init__(self, baseline_path: Optional[Path] = None):
        self.baseline_path = baseline_path
        self.logger = logging.getLogger(__name__)
        
    def calculate_metrics(self, events_df: pd.DataFrame) -> DriftMetrics:
        # Basic counts
        user_count = events_df['user_id'].nunique()
        movie_count = events_df['movie_id'].nunique()
        event_count = len(events_df)

        # Rating statistics
        ratings = events_df[events_df['rating'].notna()]['rating']
        avg_rating = ratings.mean() if len(ratings) > 0 else 0.0

        # Rating distribution
        rating_dist = events_df[events_df['rating'].notna()]['rating'].value_counts().to_dict()
        rating_dist = {int(k): v for k, v in rating_dist.items()}

        # Event type distribution
        event_type_dist = events_df['event_type'].value_counts().to_dict()

        # Timestamp range – robust parsing
        timestamps = pd.to_datetime(
            events_df['timestamp'],
            errors="coerce",   # drop unparseable rows instead of throwing
            utc=True,
            format="mixed"     # let pandas infer ISO8601 variants (needs recent pandas)
        )
        # If your pandas is older and doesn't support format="mixed", just drop that arg:
        # timestamps = pd.to_datetime(events_df['timestamp'], errors="coerce", utc=True)

        valid_ts = timestamps.dropna()
        if len(valid_ts) > 0:
            timestamp_range = (valid_ts.min().isoformat(), valid_ts.max().isoformat())
        else:
            timestamp_range = ("", "")

        quality_score = self._calculate_quality_score(events_df)

        return DriftMetrics(
            user_count=user_count,
            movie_count=movie_count,
            event_count=event_count,
            avg_rating=avg_rating,
            rating_distribution=rating_dist,
            event_type_distribution=event_type_dist,
            timestamp_range=timestamp_range,
            data_quality_score=quality_score,
        )

    
    def _calculate_quality_score(self, events_df: pd.DataFrame) -> float:
        """Calculate overall data quality score"""
        score = 1.0
        
        # Penalize missing user IDs
        missing_users = events_df['user_id'].isna().sum()
        score -= (missing_users / len(events_df)) * 0.3
        
        # Penalize missing movie IDs for watch/rating events
        watch_rating_events = events_df[events_df['event_type'].isin(['watch', 'rating'])]
        missing_movies = watch_rating_events['movie_id'].isna().sum()
        if len(watch_rating_events) > 0:
            score -= (missing_movies / len(watch_rating_events)) * 0.3
        
        # Penalize invalid ratings
        invalid_ratings = events_df[
            (events_df['rating'].notna()) & 
            ((events_df['rating'] < 1) | (events_df['rating'] > 5))
        ]
        if len(events_df[events_df['rating'].notna()]) > 0:
            score -= (len(invalid_ratings) / len(events_df[events_df['rating'].notna()])) * 0.2
        
        # Penalize duplicate events
        duplicates = events_df.duplicated(subset=['user_id', 'movie_id', 'timestamp']).sum()
        score -= (duplicates / len(events_df)) * 0.2
        
        return max(0.0, score)
    
    def detect_drift(self, current_metrics: DriftMetrics, 
                    baseline_metrics: Optional[DriftMetrics] = None) -> DriftResult:
        """Detect drift between current and baseline metrics"""
        
        if baseline_metrics is None:
            # Load baseline from file if available
            baseline_metrics = self._load_baseline_metrics()
        
        # If no baseline or baseline has no data, save current as baseline and proceed
        if baseline_metrics is None or baseline_metrics.event_count == 0:
            # No valid baseline available - save current as baseline and proceed
            self._save_baseline_metrics(current_metrics)
            return DriftResult(
                has_drift=False,
                drift_score=0.0,
                drift_details={"message": "No valid baseline available, using current data as baseline"},
                recommendation="proceed"
            )
        
        # Calculate drift scores for different metrics
        drift_details = {}
        drift_scores = []
        
        # User count drift
        user_drift = abs(current_metrics.user_count - baseline_metrics.user_count) / max(baseline_metrics.user_count, 1)
        drift_details['user_count_drift'] = user_drift
        drift_scores.append(user_drift)
        
        # Movie count drift
        movie_drift = abs(current_metrics.movie_count - baseline_metrics.movie_count) / max(baseline_metrics.movie_count, 1)
        drift_details['movie_count_drift'] = movie_drift
        drift_scores.append(movie_drift)
        
        # Event count drift
        event_drift = abs(current_metrics.event_count - baseline_metrics.event_count) / max(baseline_metrics.event_count, 1)
        drift_details['event_count_drift'] = event_drift
        drift_scores.append(event_drift)
        
        # Rating distribution drift
        rating_drift = self._calculate_distribution_drift(
            current_metrics.rating_distribution,
            baseline_metrics.rating_distribution
        )
        drift_details['rating_distribution_drift'] = rating_drift
        drift_scores.append(rating_drift)
        
        # Event type distribution drift
        event_type_drift = self._calculate_distribution_drift(
            current_metrics.event_type_distribution,
            baseline_metrics.event_type_distribution
        )
        drift_details['event_type_distribution_drift'] = event_type_drift
        drift_scores.append(event_type_drift)
        
        # Data quality drift
        quality_drift = abs(current_metrics.data_quality_score - baseline_metrics.data_quality_score)
        drift_details['quality_drift'] = quality_drift
        drift_scores.append(quality_drift)
        
        # Overall drift score (weighted average)
        overall_drift = np.mean(drift_scores)
        
        # Determine recommendation
        if overall_drift < 0.1:  # Less than 10% drift
            recommendation = "proceed"
        elif overall_drift < 0.3:  # 10-30% drift
            recommendation = "warning"
        else:  # More than 30% drift
            recommendation = "error"
        
        drift_details['overall_drift_score'] = overall_drift
        drift_details['baseline_metrics'] = baseline_metrics.__dict__
        drift_details['current_metrics'] = current_metrics.__dict__
        
        return DriftResult(
            has_drift=overall_drift > 0.1,
            drift_score=overall_drift,
            drift_details=drift_details,
            recommendation=recommendation
        )
    
    def _calculate_distribution_drift(self, current: Dict[str, int], 
                                    baseline: Dict[str, int]) -> float:
        """Calculate drift between two distributions"""
        all_keys = set(current.keys()) | set(baseline.keys())
        
        if not all_keys:
            return 0.0
        
        # Normalize distributions
        current_total = sum(current.values())
        baseline_total = sum(baseline.values())
        
        if current_total == 0 or baseline_total == 0:
            return 1.0  # Maximum drift if one is empty
        
        drift_sum = 0.0
        for key in all_keys:
            current_prob = current.get(key, 0) / current_total
            baseline_prob = baseline.get(key, 0) / baseline_total
            drift_sum += abs(current_prob - baseline_prob)
        
        return drift_sum / 2  # Normalize to 0-1 range
    
    def _load_baseline_metrics(self) -> Optional[DriftMetrics]:
        """Load baseline metrics from file"""
        if self.baseline_path and self.baseline_path.exists():
            try:
                with open(self.baseline_path, 'r') as f:
                    data = json.load(f)

                rd = data.get("rating_distribution", {})
                data["rating_distribution"] = {int(k): v for k, v in rd.items()}
                return DriftMetrics(**data)
            except Exception as e:
                self.logger.warning(f"Failed to load baseline metrics: {e}")
        return None
    
    def _save_baseline_metrics(self, metrics: DriftMetrics):
        """Save metrics as new baseline"""
        if self.baseline_path:
            self.baseline_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with open(self.baseline_path, 'w') as f:
                    json.dump(metrics.__dict__, f, indent=2)
                self.logger.info(f"Saved baseline metrics to {self.baseline_path}")
            except Exception as e:
                self.logger.error(f"Failed to save baseline metrics: {e}")


def run_drift_detection(
    days_back: int = 1,
) -> Optional[DriftResult]:
    """
    Compute data drift metrics using recent telemetry events and compare
    against a baseline.

    Uses the DataDriftDetector defined in telemetry_drift.py.
    """
    # Collect events from the last `days_back` days
    files = sorted(EVENTS_DIR.glob("*.jsonl"))[-max(1, days_back):]
    rows: List[Dict[str, Any]] = []

    for evt in _iter_events(files):
        try:
            ts = _parse_ts(evt.get("ts", ""))
        except Exception:
            continue

        rows.append(
            {
                "timestamp": ts.isoformat(),
                "user_id": evt.get("user_id"),
                "movie_id": evt.get("movie_id"),
                "rating": evt.get("rating"),
                # your DriftMetrics expects 'event_type'
                "event_type": evt.get("type"),
            }
        )

    if not rows:
        return None

    events_df = pd.DataFrame(rows)

    # Instantiate detector here (or pass via argument if you prefer)
    detector = DataDriftDetector(baseline_path=DRIFT_BASELINE_PATH)

    current_metrics = detector.calculate_metrics(events_df)
    drift_result = detector.detect_drift(current_metrics)

    # Export to Prometheus
    TELEMETRY_DRIFT_SCORE.set(drift_result.drift_score)
    TELEMETRY_DRIFT_FLAG.set(1 if drift_result.has_drift else 0)
    TELEMETRY_DRIFT_QUALITY.set(current_metrics.data_quality_score)

    rec_code_map = {"proceed": 0, "warning": 1, "error": 2}
    rec_code = rec_code_map.get(drift_result.recommendation, -1)
    TELEMETRY_DRIFT_RECOMMENDATION.set(rec_code)

    # Persist detailed drift report (optional, but nice for debugging)
    out_file = DRIFT_REPORTS_DIR / f"drift_eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    try:
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "timestamp": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                    "drift_result": {
                        "has_drift": drift_result.has_drift,
                        "drift_score": drift_result.drift_score,
                        "recommendation": drift_result.recommendation,
                        "details": drift_result.drift_details,
                    },
                },
                f,
                indent=2,
            )
    except Exception as e:
        # non-fatal
        logging.getLogger("telemetry").error(f"Failed to write drift report: {e}")

    return drift_result


# ────────────────────────────────────────────────────────────────────────────────
# Telemetry monitor (Kafka + SSH + evaluation loop)
# ────────────────────────────────────────────────────────────────────────────────

class TelemetryMonitor:
    def __init__(self):
        self.cfg = _load_config()
        self.logger = _setup_logger(_day_paths()[0])
        self.consumer: Optional[KafkaConsumer] = None
        self.ssh_proc: Optional[subprocess.Popen] = None

        # In-memory buffer for recent recommendation events per user
        # Each entry: {"ts": datetime, "movies": [str], "model_id": str, "watch_hit_recorded": bool}
        self._rec_buffer: Dict[str, deque] = defaultdict(lambda: deque(maxlen=5))

        # Match window for linking recs with watch/rating events
        self._match_window = timedelta(
            minutes=int(os.environ.get("TELEMETRY_MATCH_WINDOW_MINUTES", "30"))
        )

    # ──────────────────────────────────────────────────────────────────────
    # Kafka / SSH wiring
    # ──────────────────────────────────────────────────────────────────────

    def _ensure_ssh_tunnel(self) -> bool:
        """Optionally bring up SSH tunnel for Kafka, based on config."""
        ssh_cfg = self.cfg.get("ssh_tunnel", {})
        if not ssh_cfg.get("enabled", False):
            return True

        if self.ssh_proc and self.ssh_proc.poll() is None:
            return True  # already running

        cmd = [
            "ssh",
            "-i",
            ssh_cfg.get("ssh_key_path", str(Path.home() / ".ssh/id_rsa")),
            "-o",
            f"StrictHostKeyChecking={ssh_cfg.get('strict_host_key_checking', 'accept-new')}",
            f"{ssh_cfg.get('ssh_user', 'tunnel')}@{ssh_cfg['ssh_host']}",
            "-L",
            f"{ssh_cfg.get('local_port', 9092)}:localhost:{ssh_cfg.get('remote_port', 9092)}",
            "-NT",
        ]
        self.logger.info("Bringing up SSH tunnel for Kafka…")
        try:
            self.ssh_proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            time.sleep(2.5)
            if self.ssh_proc.poll() is None:
                self.logger.info("SSH tunnel established.")
                return True
            _, err = self.ssh_proc.communicate(timeout=3)
            self.logger.error(f"SSH tunnel failed: {err.decode(errors='ignore')}")
        except Exception as e:
            self.logger.error(f"SSH tunnel exception: {e}")
        return False

    def _ensure_consumer(self):
        """Create KafkaConsumer if it does not exist yet."""
        if self.consumer:
            return

        bootstrap = self.cfg["kafka"]["bootstrap_local"]
        topic = self.cfg["kafka"]["topic"]
        group_id = self.cfg["kafka"].get("group_id", "telemetry-collector")

        self.logger.info(
            f"Creating KafkaConsumer topic={topic} bootstrap={bootstrap} group={group_id}"
        )
        self.consumer = KafkaConsumer(
            topic,
            bootstrap_servers=[bootstrap],
            group_id=group_id,
            value_deserializer=lambda m: m.decode("utf-8"),
            auto_offset_reset="latest",
            enable_auto_commit=False,
            consumer_timeout_ms=1000,
            security_protocol="PLAINTEXT",
        )
        self.logger.info("KafkaConsumer created; waiting for messages…")

    # ──────────────────────────────────────────────────────────────────────
    # Main collection loop (one window)
    # ──────────────────────────────────────────────────────────────────────

    def consume_for(self, seconds: int = 60):
        """
        Consume Kafka messages for `seconds`, write events to JSONL,
        and update Prometheus counters.
        """
        day_log, day_jsonl = _day_paths()
        self.logger = _setup_logger(day_log)

        t_end = time.time() + seconds
        n_total = 0
        last_beat = time.time()
        counts: Dict[str, int] = {
            "recommendation": 0,
            "watch": 0,
            "rating": 0,
            "other": 0,
        }

        self.logger.info(f"⏱️ Collecting for {seconds}s…")
        window_start = time.time()

        while time.time() < t_end:
            try:
                msgs = self.consumer.poll(timeout_ms=1000)
            except Exception as e:
                self.logger.error(f"Kafka consume error: {e}")
                time.sleep(1.0)
                continue

            for _, batch in msgs.items():
                for msg in batch:
                    raw = msg.value
                    evt = _parse_line(raw)
                    if not evt:
                        counts["other"] += 1
                        TELEMETRY_EVENTS_TOTAL.labels(event_type="other").inc()
                        continue

                    etype = evt.get("type", "other")

                    # Track HTTP status for recommendation events
                    if etype == "recommendation":
                        status = int(evt.get("status", 0) or 0)
                        status_class = f"{status // 100}xx" if status else "unknown"
                        TELEMETRY_RECOMMENDATION_STATUS.labels(
                            status=str(status),
                            status_class=status_class,
                        ).inc()

                    counts[etype] = counts.get(etype, 0) + 1
                    TELEMETRY_EVENTS_TOTAL.labels(event_type=etype).inc()

                    _append_jsonl(day_jsonl, evt)
                    n_total += 1

                    # Online HitRate@K / AvgRating@K metrics
                    self._update_online_metrics(evt)

            if time.time() - last_beat > 5:
                self.logger.info(
                    f"Heartbeat: {n_total} events "
                    f"(rec={counts['recommendation']}, "
                    f"watch={counts['watch']}, "
                    f"rating={counts['rating']}, "
                    f"other={counts['other']})…"
                )
                last_beat = time.time()

        window_end = time.time()
        TELEMETRY_LAST_WINDOW_TS.set(window_end)
        TELEMETRY_LAST_WINDOW_DURATION.set(window_end - window_start)
        self.logger.info(f"✅ Telemetry window complete — captured {n_total} events")

    # ──────────────────────────────────────────────────────────────────────
    # Periodic scheduler
    # ──────────────────────────────────────────────────────────────────────

    def run_periodically(
        self,
        active_seconds: int = 60,
        interval_minutes: int = 10,
        days_back: int = 2,
        window_minutes: int = 30,
        K: int = 20,
    ):
        """
        Scheduler:
        - Ensure SSH tunnel and Kafka consumer
        - Every `interval_minutes`:
            * consume_for(active_seconds)
            * evaluate() over recent telemetry, export summary metrics
        """
        self.logger.info("Starting telemetry scheduler…")
        if not self._ensure_ssh_tunnel():
            self.logger.error("❌ Could not establish SSH tunnel; telemetry idle.")
            return

        self._ensure_consumer()

        interval_sec = max(60, int(interval_minutes * 60))
        active_sec = max(10, int(active_seconds))
        self.logger.info(f"Schedule: {active_sec}s active every {interval_sec}s")

        while True:
            t0 = time.time()
            try:
                self.consume_for(seconds=active_sec)

                # Offline evaluation (HitRate@K_watch, AverageRating@K)
                try:
                    result = evaluate(
                        days_back=days_back,
                        window_minutes=window_minutes,
                        K=K,
                    )
                    hr = result.get("HitRate@K_watch")
                    ar = result.get("AverageRating@K")
                    if hr is not None:
                        TELEMETRY_ONLINE_HITRATE.set(hr)
                    if ar is not None:
                        TELEMETRY_ONLINE_AVG_RATING.set(ar)
                except Exception as e:
                    self.logger.error(f"Telemetry evaluation error: {e}")
                
                try:
                    drift_result = run_drift_detection(days_back=days_back)
                    if drift_result is not None:
                        self.logger.info(
                            "Drift detection: score=%.3f recommendation=%s",
                            drift_result.drift_score,
                            drift_result.recommendation,
                        )
                    else:
                        self.logger.info(
                            "Drift detection: no events available for drift window."
                        )
                except Exception as e:
                    self.logger.error(f"Telemetry drift detection error: {e}")
                    
            except Exception as e:
                self.logger.error(f"Telemetry cycle error: {e}")

            elapsed = time.time() - t0
            sleep_for = max(0.0, interval_sec - elapsed)
            self.logger.info(f"Sleeping {sleep_for:.1f}s until next collection window…")
            time.sleep(sleep_for)

    # ──────────────────────────────────────────────────────────────────────
    # Online metrics: HitRate@K (watch), AvgRating@K
    # ──────────────────────────────────────────────────────────────────────

    def _update_online_metrics(self, evt: dict):
        """
        Update Prometheus counters for HitRate@K (watch) and AvgRating@K
        using a rolling buffer of recent recommendations per user.

        - On recommendation:
            * store in _rec_buffer[user]
            * increment TELEMETRY_REC_TOTAL
        - On watch/rating:
            * look back over recent recs within match_window
            * if movie is in rec list:
                - watch: increment TELEMETRY_REC_WATCH_HITS once per rec
                - rating: add to sum & count
        """
        etype = evt.get("type")
        user = str(evt.get("user_id", "")).strip()
        if not user:
            return

        ts = _parse_ts(evt.get("ts", ""))

        # Recommendation events: add to buffer + increment total
        if etype == "recommendation":
            movies = [str(m) for m in evt.get("movies", [])]
            if not movies:
                return

            model_id = str(evt.get("model_id", "unknown")).strip() or "unknown"

            self._rec_buffer[user].append(
                {
                    "ts": ts,
                    "movies": movies,
                    "model_id": model_id,
                    "watch_hit_recorded": False,
                }
            )

            TELEMETRY_REC_TOTAL.labels(model_id=model_id).inc()
            return

        # Only watch/rating events below
        if etype not in ("watch", "rating"):
            return

        movie_id = str(evt.get("movie_id", "")).strip()
        if not movie_id or user not in self._rec_buffer:
            return

        # Look at recent recs for this user, newest first
        for rec in reversed(self._rec_buffer[user]):
            r_ts = rec["ts"]
            r_list = rec["movies"]
            r_model_id = rec["model_id"]

            # Too old or after the watch/rating timestamp
            if ts < r_ts or (ts - r_ts) > self._match_window:
                continue

            if movie_id not in r_list:
                continue

            # Match found between this event and that recommendation
            if etype == "watch":
                # Only count first successful watch per recommendation
                if not rec["watch_hit_recorded"]:
                    TELEMETRY_REC_WATCH_HITS.labels(model_id=r_model_id).inc()
                    rec["watch_hit_recorded"] = True

            elif etype == "rating":
                rating_val = evt.get("rating", None)
                try:
                    rating_val = float(rating_val)
                except (TypeError, ValueError):
                    rating_val = None

                if rating_val is not None:
                    TELEMETRY_REC_RATING_SUM.labels(model_id=r_model_id).inc(
                        rating_val
                    )
                    TELEMETRY_REC_RATING_COUNT.labels(model_id=r_model_id).inc(1.0)

            # Only match the most recent valid recommendation
            break



# ────────────────────────────────────────────────────────────────────────────────
# Entry point
# ────────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Telemetry monitor (collect + eval)")
    parser.add_argument(
        "--active-seconds",
        type=int,
        default=int(os.environ.get("TELEMETRY_ACTIVE_SECONDS", "60")),
        help="Seconds to actively consume from Kafka each interval.",
    )
    parser.add_argument(
        "--interval-minutes",
        type=int,
        default=int(os.environ.get("TELEMETRY_INTERVAL_MINUTES", "10")),
        help="Minutes between the start of each collection window.",
    )
    parser.add_argument(
        "--days-back",
        type=int,
        default=int(os.environ.get("TELEMETRY_DAYS_BACK", "2")),
        help="Days of telemetry to use for evaluation.",
    )
    parser.add_argument(
        "--window-minutes",
        type=int,
        default=int(os.environ.get("TELEMETRY_WINDOW_MINUTES", "30")),
        help="ΔT window (minutes) to link recs with watches/ratings.",
    )
    parser.add_argument(
        "--k",
        type=int,
        default=int(os.environ.get("TELEMETRY_K", "20")),
        help="K for HitRate@K and AverageRating@K.",
    )
    parser.add_argument(
        "--metrics-port",
        type=int,
        default=int(os.environ.get("TELEMETRY_METRICS_PORT", "9100")),
        help="Port for Prometheus metrics HTTP server.",
    )

    args = parser.parse_args()

    # Start Prometheus metrics server
    start_http_server(args.metrics_port)

    monitor = TelemetryMonitor()
    monitor.run_periodically(
        active_seconds=args.active_seconds,
        interval_minutes=args.interval_minutes,
        days_back=args.days_back,
        window_minutes=args.window_minutes,
        K=args.k,
    )
