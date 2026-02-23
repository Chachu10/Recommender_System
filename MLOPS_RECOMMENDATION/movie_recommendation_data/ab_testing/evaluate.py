#!/usr/bin/env python3
"""
A/B Testing Evaluation Script

Analyzes telemetry data to compare performance between two model versions.
Uses statistical tests (t-test, chi-square) to determine significance.

Usage:
    python -m ab_testing.evaluate --telemetry-dir data/telemetry/events --output reports/ab_test_results.json
"""

import argparse
import json
import statistics
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import sys

# Try to import scipy for statistical tests, fallback to basic stats if not available
try:
    from scipy import stats
    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False
    print("Warning: scipy not available. Statistical tests will be limited.", file=sys.stderr)

ROOT_DIR = Path(__file__).resolve().parents[1]


def load_telemetry_events(telemetry_dir: Path, start_date: Optional[str] = None, 
                          end_date: Optional[str] = None) -> List[Dict]:
    """Load telemetry events from JSONL files"""
    events = []
    telemetry_path = Path(telemetry_dir)
    
    if not telemetry_path.exists():
        print(f"Warning: Telemetry directory not found: {telemetry_path}")
        return events
    
    # Determine date range
    if start_date:
        start = datetime.fromisoformat(start_date)
    else:
        start = datetime.now() - timedelta(days=7)  # Default: last 7 days
    
    if end_date:
        end = datetime.fromisoformat(end_date)
    else:
        end = datetime.now()
    
    # Load events from date range
    current = start
    while current <= end:
        day_str = current.strftime("%Y-%m-%d")
        jsonl_file = telemetry_path / f"{day_str}.jsonl"
        
        if jsonl_file.exists():
            with open(jsonl_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            event = json.loads(line)
                            events.append(event)
                        except json.JSONDecodeError:
                            continue
        
        current += timedelta(days=1)
    
    return events


def extract_ab_groups_from_logs(log_dir: Path) -> Dict[str, str]:
    """
    Extract A/B group assignments from load balancer logs.
    Returns dict mapping user_id -> ab_group
    """
    ab_assignments = {}
    log_path = Path(log_dir)
    
    if not log_path.exists():
        return ab_assignments
    
    # Look for load balancer logs (you may need to adjust the pattern)
    for log_file in log_path.glob("*.log"):
        try:
            with open(log_file, "r", encoding="utf-8") as f:
                for line in f:
                    if "A/B Test:" in line or "user_id=" in line:
                        # Parse log line to extract user_id and group
                        # Format: "A/B Test: user_id=12345, group=control, ..."
                        parts = line.split(",")
                        user_id = None
                        group = None
                        for part in parts:
                            if "user_id=" in part:
                                user_id = part.split("user_id=")[1].strip()
                            if "group=" in part:
                                group = part.split("group=")[1].strip()
                        
                        if user_id and group:
                            ab_assignments[user_id] = group
        except Exception as e:
            print(f"Warning: Could not parse log file {log_file}: {e}")
    
    return ab_assignments


def infer_groups_from_model_versions(events: List[Dict], 
                                     group_a_models: List[str],
                                     group_b_models: List[str]) -> Dict[str, str]:
    """
    Infer A/B groups from model_id/version in events.
    This is a fallback if explicit group assignments aren't available.
    """
    assignments = {}
    for event in events:
        if event.get("type") == "recommendation":
            user_id = event.get("user_id")
            model_id = event.get("model_id", "")
            
            if not user_id:
                continue
            
            # Assign based on model version
            if any(m in model_id for m in group_a_models):
                assignments[user_id] = "control"
            elif any(m in model_id for m in group_b_models):
                assignments[user_id] = "treatment"
            # If not assigned yet, assign based on first model seen
            elif user_id not in assignments:
                # Default: assign based on hash (consistent)
                import hashlib
                hash_val = int(hashlib.md5(str(user_id).encode()).hexdigest(), 16)
                assignments[user_id] = "treatment" if (hash_val % 2 == 0) else "control"
    
    return assignments


def calculate_metrics(events: List[Dict], ab_assignments: Dict[str, str],
                      group_name: str) -> Dict:
    """Calculate metrics for a specific A/B test group"""
    group_events = [e for e in events 
                   if e.get("user_id") in ab_assignments 
                   and ab_assignments[e.get("user_id")] == group_name]
    
    recommendations = [e for e in group_events if e.get("type") == "recommendation"]
    watches = [e for e in group_events if e.get("type") == "watch"]
    ratings = [e for e in group_events if e.get("type") == "rating"]
    
    # Extract recommended movies
    recommended_movies = set()
    user_recommendations = defaultdict(list)  # user_id -> list of movie_ids
    
    for rec in recommendations:
        user_id = rec.get("user_id")
        movies = rec.get("movies", [])
        if user_id and movies:
            user_recommendations[user_id].extend(movies)
            recommended_movies.update(movies)
    
    # Calculate HitRate@K: did users interact with recommended movies?
    # Time window: 30 minutes (as per M2 requirements)
    hit_watches = 0
    hit_ratings = 0
    total_recommendations = len(recommendations)
    
    # Match watches/ratings to recommendations within 30 minutes
    for rec in recommendations:
        user_id = rec.get("user_id")
        rec_ts = rec.get("ts")
        rec_movies = set(rec.get("movies", []))
        
        if not user_id or not rec_ts:
            continue
        
        try:
            rec_time = datetime.fromisoformat(rec_ts.replace("Z", "+00:00"))
        except:
            continue
        
        # Check for watches within 30 minutes
        for watch in watches:
            if watch.get("user_id") != user_id:
                continue
            watch_movie = watch.get("movie_id")
            if watch_movie in rec_movies:
                try:
                    watch_time = datetime.fromisoformat(watch.get("ts", "").replace("Z", "+00:00"))
                    if 0 <= (watch_time - rec_time).total_seconds() <= 1800:  # 30 minutes
                        hit_watches += 1
                        break
                except:
                    continue
        
        # Check for ratings within 30 minutes
        for rating in ratings:
            if rating.get("user_id") != user_id:
                continue
            rating_movie = rating.get("movie_id")
            if rating_movie in rec_movies:
                try:
                    rating_time = datetime.fromisoformat(rating.get("ts", "").replace("Z", "+00:00"))
                    if 0 <= (rating_time - rec_time).total_seconds() <= 1800:  # 30 minutes
                        hit_ratings += 1
                        break
                except:
                    continue
    
    # Calculate metrics
    hitrate_watch = hit_watches / total_recommendations if total_recommendations > 0 else 0.0
    hitrate_rating = hit_ratings / total_recommendations if total_recommendations > 0 else 0.0
    
    # Average rating of recommended movies that were rated
    rated_movies = [r for r in ratings if r.get("movie_id") in recommended_movies]
    avg_rating = statistics.mean([r.get("rating", 0) for r in rated_movies]) if rated_movies else 0.0
    
    # Response time metrics
    response_times = [r.get("response_time_ms", 0) for r in recommendations if r.get("response_time_ms")]
    avg_response_time = statistics.mean(response_times) if response_times else 0.0
    
    return {
        "group": group_name,
        "total_recommendations": total_recommendations,
        "total_watches": len(watches),
        "total_ratings": len(ratings),
        "hitrate_watch": hitrate_watch,
        "hitrate_rating": hitrate_rating,
        "avg_rating": avg_rating,
        "avg_response_time_ms": avg_response_time,
        "unique_users": len(set(e.get("user_id") for e in group_events)),
        "unique_movies_recommended": len(recommended_movies)
    }


def statistical_tests(control_metrics: Dict, treatment_metrics: Dict, 
                     control_events: List[Dict], treatment_events: List[Dict]) -> Dict:
    """Perform statistical tests to compare groups"""
    results = {}
    
    # Extract data for tests
    control_recs = [e for e in control_events if e.get("type") == "recommendation"]
    treatment_recs = [e for e in treatment_events if e.get("type") == "recommendation"]
    
    # 1. Chi-square test for HitRate (binary outcome)
    if HAS_SCIPY and control_metrics["total_recommendations"] > 0 and treatment_metrics["total_recommendations"] > 0:
        # Contingency table: [hits, misses] for each group
        control_hits = int(control_metrics["hitrate_watch"] * control_metrics["total_recommendations"])
        control_misses = control_metrics["total_recommendations"] - control_hits
        
        treatment_hits = int(treatment_metrics["hitrate_watch"] * treatment_metrics["total_recommendations"])
        treatment_misses = treatment_metrics["total_recommendations"] - treatment_hits
        
        contingency = [[control_hits, control_misses], [treatment_hits, treatment_misses]]
        chi2, p_value_chi2 = stats.chi2_contingency(contingency)[:2]
        
        results["chi_square_test"] = {
            "statistic": float(chi2),
            "p_value": float(p_value_chi2),
            "significant": p_value_chi2 < 0.05,
            "interpretation": "Significant difference" if p_value_chi2 < 0.05 else "No significant difference"
        }
    
    # 2. T-test for response times
    control_response_times = [r.get("response_time_ms", 0) for r in control_recs if r.get("response_time_ms")]
    treatment_response_times = [r.get("response_time_ms", 0) for r in treatment_recs if r.get("response_time_ms")]
    
    if HAS_SCIPY and len(control_response_times) > 1 and len(treatment_response_times) > 1:
        t_stat, p_value_t = stats.ttest_ind(control_response_times, treatment_response_times)
        results["t_test_response_time"] = {
            "statistic": float(t_stat),
            "p_value": float(p_value_t),
            "significant": p_value_t < 0.05,
            "interpretation": "Significant difference" if p_value_t < 0.05 else "No significant difference"
        }
    
    # 3. T-test for ratings (if available)
    control_ratings = [r.get("rating", 0) for r in control_events if r.get("type") == "rating"]
    treatment_ratings = [r.get("rating", 0) for r in treatment_events if r.get("type") == "rating"]
    
    if HAS_SCIPY and len(control_ratings) > 1 and len(treatment_ratings) > 1:
        t_stat_rating, p_value_rating = stats.ttest_ind(control_ratings, treatment_ratings)
        results["t_test_ratings"] = {
            "statistic": float(t_stat_rating),
            "p_value": float(p_value_rating),
            "significant": p_value_rating < 0.05,
            "interpretation": "Significant difference" if p_value_rating < 0.05 else "No significant difference"
        }
    
    return results


def main():
    parser = argparse.ArgumentParser(description="Evaluate A/B test results")
    parser.add_argument("--telemetry-dir", type=Path, 
                       default=ROOT_DIR / "data" / "telemetry" / "events",
                       help="Directory containing telemetry JSONL files")
    parser.add_argument("--log-dir", type=Path,
                       default=ROOT_DIR / "data" / "telemetry" / "logs",
                       help="Directory containing load balancer logs")
    parser.add_argument("--output", type=Path,
                       default=ROOT_DIR.parent / "reports" / "ab_test_results.json",
                       help="Output file for results")
    parser.add_argument("--start-date", type=str, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end-date", type=str, help="End date (YYYY-MM-DD)")
    parser.add_argument("--group-a-models", nargs="+", default=["v1", "control"],
                       help="Model IDs/versions for control group")
    parser.add_argument("--group-b-models", nargs="+", default=["v2", "treatment"],
                       help="Model IDs/versions for treatment group")
    
    args = parser.parse_args()
    
    print("Loading telemetry events...")
    events = load_telemetry_events(args.telemetry_dir, args.start_date, args.end_date)
    print(f"Loaded {len(events)} events")
    
    # Extract A/B group assignments
    print("Extracting A/B group assignments...")
    ab_assignments = extract_ab_groups_from_logs(args.log_dir)
    
    # Fallback: infer from model versions
    if not ab_assignments:
        print("No explicit group assignments found, inferring from model versions...")
        ab_assignments = infer_groups_from_model_versions(
            events, args.group_a_models, args.group_b_models
        )
    
    print(f"Found assignments for {len(ab_assignments)} users")
    
    # Calculate metrics for each group
    print("Calculating metrics...")
    control_metrics = calculate_metrics(events, ab_assignments, "control")
    treatment_metrics = calculate_metrics(events, ab_assignments, "treatment")
    
    # Separate events by group for statistical tests
    control_events = [e for e in events 
                     if e.get("user_id") in ab_assignments 
                     and ab_assignments[e.get("user_id")] == "control"]
    treatment_events = [e for e in events 
                       if e.get("user_id") in ab_assignments 
                       and ab_assignments[e.get("user_id")] == "treatment"]
    
    # Perform statistical tests
    print("Performing statistical tests...")
    test_results = statistical_tests(control_metrics, treatment_metrics, 
                                   control_events, treatment_events)
    
    # Compile results
    results = {
        "experiment_date": datetime.now().isoformat(),
        "date_range": {
            "start": args.start_date or (datetime.now() - timedelta(days=7)).isoformat(),
            "end": args.end_date or datetime.now().isoformat()
        },
        "total_events": len(events),
        "users_assigned": len(ab_assignments),
        "control": control_metrics,
        "treatment": treatment_metrics,
        "statistical_tests": test_results,
        "summary": {
            "hitrate_watch_diff": treatment_metrics["hitrate_watch"] - control_metrics["hitrate_watch"],
            "hitrate_rating_diff": treatment_metrics["hitrate_rating"] - control_metrics["hitrate_rating"],
            "avg_rating_diff": treatment_metrics["avg_rating"] - control_metrics["avg_rating"],
            "response_time_diff_ms": treatment_metrics["avg_response_time_ms"] - control_metrics["avg_response_time_ms"]
        }
    }
    
    # Save results
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    
    print(f"\nResults saved to {args.output}")
    print("\n=== A/B Test Results ===")
    print(f"Control Group:")
    print(f"  HitRate@20 (watch): {control_metrics['hitrate_watch']:.4f}")
    print(f"  HitRate@20 (rating): {control_metrics['hitrate_rating']:.4f}")
    print(f"  Avg Rating: {control_metrics['avg_rating']:.2f}")
    print(f"  Avg Response Time: {control_metrics['avg_response_time_ms']:.2f} ms")
    print(f"\nTreatment Group:")
    print(f"  HitRate@20 (watch): {treatment_metrics['hitrate_watch']:.4f}")
    print(f"  HitRate@20 (rating): {treatment_metrics['hitrate_rating']:.4f}")
    print(f"  Avg Rating: {treatment_metrics['avg_rating']:.2f}")
    print(f"  Avg Response Time: {treatment_metrics['avg_response_time_ms']:.2f} ms")
    print(f"\nDifference:")
    print(f"  HitRate@20 (watch): {results['summary']['hitrate_watch_diff']:+.4f}")
    print(f"  HitRate@20 (rating): {results['summary']['hitrate_rating_diff']:+.4f}")
    print(f"  Avg Rating: {results['summary']['avg_rating_diff']:+.2f}")
    
    if test_results:
        print(f"\nStatistical Tests:")
        for test_name, test_result in test_results.items():
            print(f"  {test_name}:")
            print(f"    p-value: {test_result.get('p_value', 'N/A'):.4f}")
            print(f"    {test_result.get('interpretation', 'N/A')}")


if __name__ == "__main__":
    main()

