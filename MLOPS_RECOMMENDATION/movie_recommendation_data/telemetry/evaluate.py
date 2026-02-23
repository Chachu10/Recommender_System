#!/usr/bin/env python3
"""
Evaluate online telemetry for HitRate@K by interaction type and average rating of recommended movies.

Metrics:
---------
HitRate@K (watch)  = fraction of recommendation events where ≥1 of top-K items was later watched
AvgRating@K        = average rating value of movies that were both recommended and later rated

A "recommendation event" is considered 'hit' if any subsequent watch
event for the same user occurs within ΔT minutes of the recommendation.

Input:
------
Telemetry JSONL files: data/telemetry/events/YYYY-MM-DD.jsonl
Each line example:
  { "type": "recommendation" | "watch" | "rating", "ts": "...", "user_id": "...", ... }

Output:
-------
Printed summary and JSON report in reports/telemetry_eval_<timestamp>.json
"""

import json
import sys
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict, deque
from typing import List, Dict, Tuple, Any

ROOT_DIR = Path(__file__).resolve().parents[1]
EVENTS_DIR = ROOT_DIR / "data" / "telemetry" / "events"
REPORTS_DIR = ROOT_DIR / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


# -------------------------------------------------------
# Utility: timestamp parsing tolerant to Kafka/ISO formats
# -------------------------------------------------------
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


# -------------------------------------------------------
# Main evaluation
# -------------------------------------------------------
def evaluate(days_back: int = 2, window_minutes: int = 30, K: int = 20) -> Dict[str, Any]:
    files = sorted(EVENTS_DIR.glob("*.jsonl"))[-max(1, days_back):]
    lookback = timedelta(minutes=window_minutes)

    # Track recommendations per user
    rec_buffer: Dict[str, deque[Tuple[datetime, List[str], str]]] = defaultdict(lambda: deque(maxlen=5))  # keep recent recs + model

    # Counters
    total_recs = 0
    hit_watch = 0
    matched_ratings = []
    rated_movie_ids = set()
    model_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
        "total": 0,
        "hit_watch": 0,
        "ratings": [],
        "rated_ids": set()
    })  # aggregate online metrics per model_id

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
                    # Check watch hits
                    if etype == "watch" and movie_id in r_list:
                        hit_watch += 1
                        model_stats[r_model_id]["hit_watch"] += 1
                    # Collect ratings for average quality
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
                    break  # only consider most recent rec within window

    hitrate_watch = round(hit_watch / total_recs, 6) if total_recs else None
    avg_rating = round(sum(matched_ratings) / len(matched_ratings), 4) if matched_ratings else None

    per_model = {}  # final summarized view keyed by model_id for dashboards/reporting
    for mid, stats in model_stats.items():
        total = stats["total"]
        ratings = stats["ratings"]
        per_model[mid] = {
            "total_recommendations": total,
            "hit_watch_events": stats["hit_watch"],
            "HitRate@K_watch": round(stats["hit_watch"] / total, 6) if total else None,
            "AverageRating@K": round(sum(ratings) / len(ratings), 4) if ratings else None,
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
        "timestamp": datetime.utcnow().isoformat(timespec="seconds") + "Z"
    }

    # Save report
    out_file = REPORTS_DIR / f"telemetry_eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    # Print readable summary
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
            print(f"  - {mid}: HitRate={stats['HitRate@K_watch']} AvgRating={stats['AverageRating@K']} Recs={stats['total_recommendations']}")
    print(f"Report saved to: {out_file}\n")

    return result


if __name__ == "__main__":
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    window = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    k = int(sys.argv[3]) if len(sys.argv) > 3 else 20
    evaluate(days_back=days, window_minutes=window, K=k)
