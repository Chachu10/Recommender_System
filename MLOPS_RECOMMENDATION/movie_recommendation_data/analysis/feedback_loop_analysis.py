#!/usr/bin/env python3
"""
Feedback Loop Analysis for Movie Recommendation System

This script performs feedback loop analysis using the world-vs-machine framework:
1. World-vs-machine framework application
2. Identification of feedback loops
3. Analysis of telemetry data for feedback loop detection
"""

import json
import sqlite3
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional, Any
from collections import defaultdict
import matplotlib.pyplot as plt
import seaborn as sns

# Set up paths
ROOT_DIR = Path(__file__).resolve().parents[1]
TELEMETRY_DIR = ROOT_DIR / "data" / "telemetry"
EVENTS_DIR = TELEMETRY_DIR / "events"
DB_PATH = ROOT_DIR / "data" / "collected" / "movie_data.db"
REPORTS_DIR = ROOT_DIR / "reports" / "feedback_loops"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# Configure plotting
sns.set_style("whitegrid")
plt.rcParams['figure.figsize'] = (12, 6)


# ============================================================================
# PART 1: WORLD-VS-MACHINE FRAMEWORK
# ============================================================================

def world_vs_machine_framework() -> Dict[str, Any]:
    """
    Apply the world-vs-machine framework to identify feedback loops.
    
    The framework distinguishes between:
    - World: The environment (users, their preferences, external factors)
    - Machine: The recommendation system (model, serving infrastructure)
    
    Feedback loops occur when machine outputs affect world inputs.
    """
    return {
        "world_assumptions": [
            {
                "assumption": "User preferences are stable and independent of recommendations",
                "validity": "Questionable - users may adapt preferences based on what they see",
                "feedback_risk": "High - recommendations shape user behavior"
            },
            {
                "assumption": "User ratings reflect true preferences",
                "validity": "Questionable - ratings may be influenced by recommendations",
                "feedback_risk": "High - recommended movies get more ratings"
            },
            {
                "assumption": "Watch events reflect independent user choices",
                "validity": "Questionable - users watch what's recommended",
                "feedback_risk": "High - recommendations directly influence watches"
            },
            {
                "assumption": "Training data distribution matches true user distribution",
                "validity": "Questionable - training data is biased by past recommendations",
                "feedback_risk": "High - model learns from biased data"
            }
        ],
        "machine_outputs": [
            "Recommendations (list of movie IDs)",
            "Model predictions (rating predictions)",
            "Cold-start recommendations (popular/segment-based)"
        ],
        "world_inputs": [
            "User watch events",
            "User rating events",
            "User recommendation requests"
        ],
        "feedback_paths": [
            {
                "path": "Recommendations → Watches → Training Data → Model → Recommendations",
                "type": "Positive feedback loop",
                "description": "Recommended movies are more likely to be watched, which increases their representation in training data, making them more likely to be recommended again",
                "consequence": "Popular movies become increasingly popular (rich-get-richer effect)"
            },
            {
                "path": "Recommendations → Ratings → Training Data → Model → Recommendations",
                "type": "Positive feedback loop",
                "description": "Recommended movies receive more ratings, which influences model training, reinforcing recommendation patterns",
                "consequence": "Model becomes overfitted to recommended content"
            },
            {
                "path": "Model Bias → Recommendations → User Behavior → Training Data → Model Bias",
                "type": "Reinforcement loop",
                "description": "If model has initial bias (e.g., toward certain genres), it recommends those more, users interact more with those, training data becomes more biased, model becomes more biased",
                "consequence": "Bias amplification over time"
            }
        ]
    }


def identify_feedback_loops() -> List[Dict[str, Any]]:
    """
    Identify specific feedback loops with negative consequences.
    """
    return [
        {
            "id": "FL1",
            "name": "Popularity Amplification Loop",
            "description": "The system recommends popular movies → users watch recommended movies → training data contains more popular movie interactions → model learns to recommend popular movies more → cycle continues. This creates a rich-get-richer effect where popular movies become increasingly dominant.",
            "components": [
                "Recommendation Service (outputs popular movies)",
                "User Behavior (watches recommended movies)",
                "Data Collection (captures watch events)",
                "Training Pipeline (trains on biased data)",
                "Model (learns popularity bias)"
            ],
            "negative_consequences": [
                "Reduced diversity in recommendations",
                "Under-representation of niche content",
                "Difficulty for new/less popular movies to gain visibility",
                "Echo chamber effect",
                "Decreased long-tail discovery"
            ],
            "evidence_indicators": [
                "Increasing concentration of recommendations in top-N movies over time",
                "Decreasing diversity metrics (e.g., genre diversity) over time",
                "Correlation between recommendation frequency and watch frequency",
                "Reduced recommendation diversity for users over time"
            ],
            "assumptions_that_enable": [
                "Users watch what's recommended (not independent choice)",
                "Training data reflects true preferences (not recommendation-influenced)",
                "Popularity is a good proxy for quality (may not be true for all users)"
            ]
        },
        {
            "id": "FL2",
            "name": "Demographic Bias Reinforcement Loop",
            "description": "If initial training data has bias toward certain demographics (e.g., male users, certain age groups), the model recommends content favored by those demographics → those users engage more → more data from those demographics → model becomes more biased toward those demographics → cycle continues. This can marginalize underrepresented groups.",
            "components": [
                "Model (has demographic bias)",
                "Recommendation Service (outputs biased recommendations)",
                "User Behavior (demographic groups engage differently)",
                "Data Collection (captures biased engagement)",
                "Training Pipeline (trains on biased data)",
                "Model (reinforces bias)"
            ],
            "negative_consequences": [
                "Worsening recommendation quality for underrepresented groups",
                "Reduced diversity in content recommendations",
                "Marginalization of certain user segments",
                "Fairness violations",
                "Decreased user satisfaction for affected groups"
            ],
            "evidence_indicators": [
                "Decreasing recommendation quality (HitRate@K) for certain demographic groups over time",
                "Increasing disparity in recommendation diversity across demographics",
                "Correlation between demographic representation in training data and recommendation quality",
                "Feedback loop: low engagement → less data → worse model → lower engagement"
            ],
            "assumptions_that_enable": [
                "All demographic groups have equal access and engagement (not true if system is biased)",
                "Training data distribution is representative (may be biased by past recommendations)",
                "Model treats all users equally (may have learned biases)"
            ]
        }
    ]


def analyze_assumptions_under_conditions() -> Dict[str, Any]:
    """
    Consider whether assumptions hold under all conditions and for all populations.
    """
    return {
        "assumption_1": {
            "assumption": "User preferences are independent of recommendations",
            "holds_for": [
                "Users with strong pre-existing preferences",
                "Users seeking specific content"
            ],
            "fails_for": [
                "New users without strong preferences",
                "Users exploring content",
                "Users influenced by recommendations"
            ],
            "population_differences": "New users and casual viewers are more influenced by recommendations than power users"
        },
        "assumption_2": {
            "assumption": "Ratings reflect true preferences",
            "holds_for": [
                "Users who rate independently",
                "Users with established preferences"
            ],
            "fails_for": [
                "Users who rate based on recommendations",
                "Users influenced by social factors",
                "Users who rate immediately after watching (may be influenced by recommendation context)"
            ],
            "population_differences": "Different user segments may have different rating behaviors"
        },
        "assumption_3": {
            "assumption": "Training data is representative",
            "holds_for": [
                "Initial training data (before system deployment)",
                "Data collected with diverse recommendation strategies"
            ],
            "fails_for": [
                "Data collected after system deployment (influenced by recommendations)",
                "Data from users who only see recommendations",
                "Data collected during periods of model bias"
            ],
            "population_differences": "Data from different time periods may have different biases"
        }
    }


# ============================================================================
# PART 2: FEEDBACK LOOP ANALYSIS ON TELEMETRY DATA
# ============================================================================

def load_telemetry_events(days_back: int = 14) -> pd.DataFrame:
    """Load telemetry events from JSONL files."""
    files = sorted(EVENTS_DIR.glob("*.jsonl"))[-max(1, days_back):]
    events = []
    
    for file_path in files:
        with open(file_path, 'r') as f:
            for line in f:
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    
    if not events:
        return pd.DataFrame()
    
    return pd.DataFrame(events)


def analyze_popularity_amplification_loop(telemetry_df: pd.DataFrame) -> Dict[str, Any]:
    """
    Analyze FL1: Popularity Amplification Loop
    
    Looks for evidence of increasing concentration of recommendations in popular movies.
    """
    if telemetry_df.empty:
        return {"error": "No telemetry data", "loop_detected": False}
    
    recommendations = telemetry_df[telemetry_df['type'] == 'recommendation'].copy()
    
    if recommendations.empty:
        return {"error": "No recommendation data", "loop_detected": False}
    
    # Convert timestamps
    recommendations['ts'] = pd.to_datetime(recommendations['ts'], errors='coerce')
    recommendations = recommendations.dropna(subset=['ts'])
    
    # Extract all recommended movies
    all_recommended_movies = []
    for _, rec in recommendations.iterrows():
        movies = rec.get('movies', [])
        if isinstance(movies, list):
            all_recommended_movies.extend(movies)
    
    if not all_recommended_movies:
        return {"error": "No movie recommendations found", "loop_detected": False}
    
    # Calculate movie recommendation frequencies
    movie_counts = pd.Series(all_recommended_movies).value_counts()
    
    # Calculate concentration metrics over time
    recommendations['date'] = recommendations['ts'].dt.date
    
    # Group by date and calculate diversity metrics
    daily_metrics = []
    for date in sorted(recommendations['date'].unique()):
        day_recs = recommendations[recommendations['date'] == date]
        day_movies = []
        for _, rec in day_recs.iterrows():
            movies = rec.get('movies', [])
            if isinstance(movies, list):
                day_movies.extend(movies)
        
        if day_movies:
            unique_movies = len(set(day_movies))
            total_recommendations = len(day_movies)
            diversity = unique_movies / total_recommendations if total_recommendations > 0 else 0
            
            # Calculate concentration (Gini coefficient or top-N share)
            movie_counts_day = pd.Series(day_movies).value_counts()
            top_10_share = movie_counts_day.head(10).sum() / total_recommendations if total_recommendations > 0 else 0
            
            daily_metrics.append({
                'date': date,
                'diversity': diversity,
                'top_10_share': top_10_share,
                'unique_movies': unique_movies,
                'total_recommendations': total_recommendations
            })
    
    daily_df = pd.DataFrame(daily_metrics)
    
    # Check for trends indicating feedback loop
    if len(daily_df) > 1:
        # Decreasing diversity over time
        diversity_trend = np.polyfit(range(len(daily_df)), daily_df['diversity'], 1)[0]
        
        # Increasing concentration over time
        concentration_trend = np.polyfit(range(len(daily_df)), daily_df['top_10_share'], 1)[0]
        
        # Correlation between recommendation frequency and watch frequency
        watches = telemetry_df[telemetry_df['type'] == 'watch'].copy()
        if not watches.empty:
            watches['ts'] = pd.to_datetime(watches['ts'], errors='coerce')
            watches = watches.dropna(subset=['ts'])
            
            # Count watches per movie
            watch_counts = watches['movie_id'].value_counts()
            
            # Calculate correlation between recommendation frequency and watch frequency
            common_movies = set(movie_counts.index) & set(watch_counts.index)
            if len(common_movies) > 10:
                rec_freq = [movie_counts.get(m, 0) for m in common_movies]
                watch_freq = [watch_counts.get(m, 0) for m in common_movies]
                correlation = np.corrcoef(rec_freq, watch_freq)[0, 1]
            else:
                correlation = 0
        else:
            correlation = 0
        
        # Determine if loop is detected
        loop_detected = (
            diversity_trend < -0.001 or  # Decreasing diversity
            concentration_trend > 0.001 or  # Increasing concentration
            correlation > 0.5  # Strong correlation between recs and watches
        )
        
        return {
            "loop_detected": loop_detected,
            "indicators": {
                "diversity_trend": diversity_trend,
                "concentration_trend": concentration_trend,
                "rec_watch_correlation": correlation,
                "final_diversity": daily_df['diversity'].iloc[-1] if len(daily_df) > 0 else 0,
                "final_top_10_share": daily_df['top_10_share'].iloc[-1] if len(daily_df) > 0 else 0
            },
            "daily_metrics": daily_df.to_dict('records'),
            "timestamp": datetime.now().isoformat()
        }
    
    return {"error": "Insufficient time series data", "loop_detected": False}


def analyze_demographic_bias_loop(telemetry_df: pd.DataFrame) -> Dict[str, Any]:
    """
    Analyze FL2: Demographic Bias Reinforcement Loop
    
    Looks for evidence of worsening recommendation quality for certain demographics.
    """
    if telemetry_df.empty:
        return {"error": "No telemetry data", "loop_detected": False}
    
    # This requires user demographic data
    if not DB_PATH.exists():
        return {"error": "Database not found", "loop_detected": False}
    
    conn = sqlite3.connect(str(DB_PATH))
    users_df = pd.read_sql_query("SELECT user_id, age, gender, occupation FROM users", conn)
    conn.close()
    
    if users_df.empty:
        return {"error": "No user demographic data", "loop_detected": False}
    
    # Merge telemetry with demographics
    telemetry_df['user_id'] = telemetry_df['user_id'].astype(str)
    users_df['user_id'] = users_df['user_id'].astype(str)
    merged = telemetry_df.merge(users_df, on='user_id', how='left')
    
    recommendations = merged[merged['type'] == 'recommendation'].copy()
    watches = merged[merged['type'] == 'watch'].copy()
    
    if recommendations.empty or watches.empty:
        return {"error": "Insufficient recommendation or watch data", "loop_detected": False}
    
    # Convert timestamps
    recommendations['ts'] = pd.to_datetime(recommendations['ts'], errors='coerce')
    watches['ts'] = pd.to_datetime(watches['ts'], errors='coerce')
    recommendations = recommendations.dropna(subset=['ts'])
    watches = watches.dropna(subset=['ts'])
    
    # Group by time period and demographic
    recommendations['date'] = recommendations['ts'].dt.date
    
    # Calculate HitRate@K by demographic group over time
    results = {}
    
    if 'gender' in merged.columns:
        gender_metrics = []
        for date in sorted(recommendations['date'].unique()):
            day_recs = recommendations[recommendations['date'] == date]
            day_watches = watches[watches['ts'].dt.date == date]
            
            for gender in merged['gender'].dropna().unique():
                gender_recs = day_recs[day_recs['gender'] == gender]
                gender_watches = day_watches[day_watches['user_id'].isin(gender_recs['user_id'])]
                
                # Calculate HitRate@K
                hits = 0
                total = len(gender_recs)
                
                for _, rec in gender_recs.iterrows():
                    rec_time = rec['ts']
                    rec_movies = rec.get('movies', [])
                    if not isinstance(rec_movies, list):
                        rec_movies = []
                    
                    user_watches = gender_watches[
                        (gender_watches['user_id'] == rec['user_id']) &
                        (gender_watches['ts'] >= rec_time) &
                        (gender_watches['ts'] <= rec_time + timedelta(minutes=30))
                    ]
                    
                    if any(movie in rec_movies for movie in user_watches['movie_id'].values):
                        hits += 1
                
                hitrate = hits / total if total > 0 else 0
                gender_metrics.append({
                    'date': date,
                    'gender': gender,
                    'hitrate': hitrate,
                    'total_recommendations': total
                })
        
        gender_df = pd.DataFrame(gender_metrics)
        
        if len(gender_df) > 1:
            # Calculate trends per gender
            gender_trends = {}
            for gender in gender_df['gender'].unique():
                gender_data = gender_df[gender_df['gender'] == gender].sort_values('date')
                if len(gender_data) > 1:
                    trend = np.polyfit(range(len(gender_data)), gender_data['hitrate'], 1)[0]
                    gender_trends[gender] = {
                        'trend': trend,
                        'initial_hitrate': gender_data['hitrate'].iloc[0],
                        'final_hitrate': gender_data['hitrate'].iloc[-1],
                        'change': gender_data['hitrate'].iloc[-1] - gender_data['hitrate'].iloc[0]
                    }
            
            # Check for diverging trends (bias reinforcement)
            if len(gender_trends) > 1:
                trends = [v['trend'] for v in gender_trends.values()]
                trend_divergence = max(trends) - min(trends)
                
                # Check if one group is improving while another is declining
                improving = [g for g, v in gender_trends.items() if v['trend'] > 0]
                declining = [g for g, v in gender_trends.items() if v['trend'] < 0]
                
                loop_detected = (
                    trend_divergence > 0.01 or  # Significant divergence
                    (len(improving) > 0 and len(declining) > 0)  # Some improving, some declining
                )
                
                results['by_gender'] = {
                    'loop_detected': loop_detected,
                    'trend_divergence': trend_divergence,
                    'gender_trends': gender_trends,
                    'improving_groups': improving,
                    'declining_groups': declining
                }
    
    return {
        "loop_detected": results.get('by_gender', {}).get('loop_detected', False) if results else False,
        "analysis": results,
        "timestamp": datetime.now().isoformat()
    }


def generate_feedback_loop_report():
    """Generate comprehensive feedback loop analysis report."""
    print("=" * 80)
    print("FEEDBACK LOOP ANALYSIS REPORT")
    print("=" * 80)
    
    # Part 1: World-vs-Machine Framework
    print("\n1. WORLD-VS-MACHINE FRAMEWORK")
    print("-" * 80)
    framework = world_vs_machine_framework()
    
    print("\nWorld Assumptions:")
    for assumption in framework['world_assumptions']:
        print(f"\n  Assumption: {assumption['assumption']}")
        print(f"    Validity: {assumption['validity']}")
        print(f"    Feedback Risk: {assumption['feedback_risk']}")
    
    print("\n\nMachine Outputs:")
    for output in framework['machine_outputs']:
        print(f"  - {output}")
    
    print("\n\nWorld Inputs:")
    for input_item in framework['world_inputs']:
        print(f"  - {input_item}")
    
    print("\n\nFeedback Paths:")
    for path in framework['feedback_paths']:
        print(f"\n  Path: {path['path']}")
        print(f"    Type: {path['type']}")
        print(f"    Description: {path['description']}")
        print(f"    Consequence: {path['consequence']}")
    
    print("\n\n2. IDENTIFIED FEEDBACK LOOPS")
    print("-" * 80)
    loops = identify_feedback_loops()
    for loop in loops:
        print(f"\n{loop['id']}: {loop['name']}")
        print(f"  Description: {loop['description']}")
        print(f"  Components:")
        for component in loop['components']:
            print(f"    - {component}")
        print(f"  Negative Consequences:")
        for consequence in loop['negative_consequences']:
            print(f"    - {consequence}")
        print(f"  Evidence Indicators:")
        for indicator in loop['evidence_indicators']:
            print(f"    - {indicator}")
    
    print("\n\n3. ASSUMPTIONS UNDER DIFFERENT CONDITIONS")
    print("-" * 80)
    assumptions = analyze_assumptions_under_conditions()
    for key, assumption_data in assumptions.items():
        print(f"\n{assumption_data['assumption']}")
        print(f"  Holds for: {', '.join(assumption_data['holds_for'])}")
        print(f"  Fails for: {', '.join(assumption_data['fails_for'])}")
        print(f"  Population differences: {assumption_data['population_differences']}")
    
    # Part 2: Telemetry Analysis
    print("\n\n4. TELEMETRY DATA ANALYSIS")
    print("-" * 80)
    
    telemetry_df = load_telemetry_events(days_back=14)
    
    if telemetry_df.empty:
        print("WARNING: No telemetry data found. Feedback loop detection cannot be completed.")
        return
    
    print(f"Loaded {len(telemetry_df)} telemetry events")
    
    # Analyze FL1: Popularity Amplification
    print("\n\nAnalyzing FL1: Popularity Amplification Loop")
    print("-" * 80)
    fl1_results = analyze_popularity_amplification_loop(telemetry_df)
    
    if 'error' not in fl1_results:
        print(f"Loop Detected: {fl1_results['loop_detected']}")
        indicators = fl1_results.get('indicators', {})
        print(f"\nIndicators:")
        print(f"  Diversity Trend: {indicators.get('diversity_trend', 0):.6f} (negative = decreasing)")
        print(f"  Concentration Trend: {indicators.get('concentration_trend', 0):.6f} (positive = increasing)")
        print(f"  Recommendation-Watch Correlation: {indicators.get('rec_watch_correlation', 0):.4f}")
        print(f"  Final Diversity: {indicators.get('final_diversity', 0):.4f}")
        print(f"  Final Top-10 Share: {indicators.get('final_top_10_share', 0):.4f}")
    else:
        print(f"Error: {fl1_results['error']}")
    
    # Analyze FL2: Demographic Bias
    print("\n\nAnalyzing FL2: Demographic Bias Reinforcement Loop")
    print("-" * 80)
    fl2_results = analyze_demographic_bias_loop(telemetry_df)
    
    if 'error' not in fl2_results:
        print(f"Loop Detected: {fl2_results['loop_detected']}")
        analysis = fl2_results.get('analysis', {})
        if 'by_gender' in analysis:
            gender_analysis = analysis['by_gender']
            print(f"\nGender Analysis:")
            print(f"  Trend Divergence: {gender_analysis.get('trend_divergence', 0):.6f}")
            print(f"  Improving Groups: {gender_analysis.get('improving_groups', [])}")
            print(f"  Declining Groups: {gender_analysis.get('declining_groups', [])}")
            print(f"\n  Trends by Gender:")
            for gender, trend_data in gender_analysis.get('gender_trends', {}).items():
                print(f"    {gender}: trend={trend_data['trend']:.6f}, change={trend_data['change']:.4f}")
    else:
        print(f"Error: {fl2_results['error']}")
    
    # Save results
    output_file = REPORTS_DIR / f"feedback_loop_analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    report_data = {
        "framework": framework,
        "identified_loops": loops,
        "assumptions": assumptions,
        "fl1_analysis": fl1_results,
        "fl2_analysis": fl2_results,
        "timestamp": datetime.now().isoformat()
    }
    
    # Convert numpy/pandas types to native Python types for JSON serialization
    def convert_to_native(obj):
        if isinstance(obj, (np.integer, np.floating)):
            return obj.item()
        elif isinstance(obj, np.bool_):
            return bool(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        elif isinstance(obj, (datetime, pd.Timestamp)):
            return obj.isoformat()
        elif hasattr(obj, 'date') and hasattr(obj, 'isoformat'):  # date objects
            return obj.isoformat()
        elif isinstance(obj, dict):
            return {k: convert_to_native(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [convert_to_native(item) for item in obj]
        elif isinstance(obj, pd.DataFrame):
            return obj.to_dict('records')
        elif isinstance(obj, pd.Series):
            return obj.to_dict()
        else:
            return obj
    
    report_data = convert_to_native(report_data)
    
    with open(output_file, 'w') as f:
        json.dump(report_data, f, indent=2)
    
    print(f"\n\nReport saved to: {output_file}")
    return report_data


if __name__ == "__main__":
    generate_feedback_loop_report()

