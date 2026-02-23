#!/usr/bin/env python3
"""
Fairness Analysis for Movie Recommendation System

This script performs a systematic fairness analysis following the process:
1. Understanding potential fairness harms
2. Exploring bias in data and sources
3. Identifying protected attributes
4. Negotiating conflicting fairness goals
5. Considering fairness vs. other system goals

Then analyzes telemetry data to assess fairness requirements.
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
REPORTS_DIR = ROOT_DIR / "reports" / "fairness"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# Configure plotting
sns.set_style("whitegrid")
plt.rcParams['figure.figsize'] = (12, 6)


# ============================================================================
# PART 1: SYSTEMATIC FAIRNESS REQUIREMENTS IDENTIFICATION
# ============================================================================

def identify_fairness_harms() -> Dict[str, List[str]]:
    """
    Step 1: Understand potential fairness harms in the recommendation system.
    
    Returns a dictionary mapping harm categories to specific concerns.
    """
    harms = {
        "allocation": [
            "Unequal recommendation quality across user groups",
            "Under-representation of certain movie genres for specific demographics",
            "Disparate recommendation diversity across user segments"
        ],
        "quality_of_service": [
            "Lower recommendation accuracy for certain user groups",
            "Slower response times for specific demographics",
            "Higher error rates for underrepresented populations"
        ],
        "stereotyping": [
            "Reinforcing gender stereotypes through genre recommendations",
            "Age-based assumptions in movie suggestions",
            "Occupation-based bias in content recommendations"
        ],
        "representation": [
            "Under-representation of certain movie types in recommendations",
            "Bias toward popular/mainstream content",
            "Limited diversity in recommended content"
        ]
    }
    return harms


def explore_data_bias() -> Dict[str, Any]:
    """
    Step 2: Explore bias in data and identify sources.
    
    Analyzes the training data for potential biases.
    """
    if not DB_PATH.exists():
        return {"error": "Database not found", "biases": []}
    
    conn = sqlite3.connect(str(DB_PATH))
    
    # Check user demographics distribution
    users_df = pd.read_sql_query("SELECT age, gender, occupation FROM users", conn)
    
    # Check event distribution by demographics
    events_df = pd.read_sql_query("""
        SELECT e.user_id, e.event_type, e.rating, u.age, u.gender, u.occupation
        FROM events e
        LEFT JOIN users u ON e.user_id = u.user_id
        WHERE u.user_id IS NOT NULL
    """, conn)
    
    biases = []
    
    # Gender distribution
    if 'gender' in users_df.columns:
        gender_dist = users_df['gender'].value_counts()
        if len(gender_dist) > 0:
            max_gender = gender_dist.max()
            min_gender = gender_dist.min()
            if max_gender > 0:
                gender_imbalance = (max_gender - min_gender) / max_gender
                biases.append({
                    "type": "gender_imbalance",
                    "severity": "high" if gender_imbalance > 0.3 else "medium" if gender_imbalance > 0.1 else "low",
                    "description": f"Gender distribution imbalance: {gender_imbalance:.2%}",
                    "data": gender_dist.to_dict()
                })
    
    # Age distribution
    if 'age' in users_df.columns:
        age_dist = users_df['age'].describe()
        biases.append({
            "type": "age_distribution",
            "description": "Age distribution in training data",
            "data": age_dist.to_dict()
        })
    
    # Rating patterns by demographics
    if len(events_df) > 0 and 'rating' in events_df.columns:
        rating_by_gender = events_df.groupby('gender')['rating'].mean()
        if len(rating_by_gender) > 1:
            rating_diff = rating_by_gender.max() - rating_by_gender.min()
            biases.append({
                "type": "rating_bias_by_gender",
                "severity": "high" if rating_diff > 0.5 else "medium" if rating_diff > 0.2 else "low",
                "description": f"Average rating difference by gender: {rating_diff:.2f}",
                "data": rating_by_gender.to_dict()
            })
    
    conn.close()
    
    return {
        "total_users": len(users_df),
        "total_events": len(events_df),
        "biases": biases
    }


def identify_protected_attributes() -> List[Dict[str, str]]:
    """
    Step 3: Identify protected attributes for fairness analysis.
    
    Returns list of protected attributes with justifications.
    """
    return [
        {
            "attribute": "gender",
            "justification": "Gender is a legally protected attribute. Recommendations should not systematically favor one gender over another.",
            "legal_basis": "Title VII, Equal Protection Clause"
        },
        {
            "attribute": "age",
            "justification": "Age-based discrimination is prohibited. Recommendation quality should be consistent across age groups.",
            "legal_basis": "Age Discrimination in Employment Act"
        },
        {
            "attribute": "occupation",
            "justification": "Occupation can correlate with socioeconomic status. Should not create echo chambers or limit content diversity.",
            "legal_basis": "Fairness principle"
        }
    ]


def negotiate_fairness_goals() -> Dict[str, Dict]:
    """
    Step 4: Negotiate conflicting fairness goals.
    
    Identifies potential conflicts and tradeoffs.
    """
    conflicts = {
        "accuracy_vs_diversity": {
            "conflict": "Maximizing recommendation accuracy may reduce diversity, which can disadvantage users seeking diverse content.",
            "tradeoff": "Balance precision@K with diversity metrics (e.g., intra-list diversity)",
            "resolution": "Use multi-objective optimization or diversity constraints"
        },
        "individual_vs_group_fairness": {
            "conflict": "Ensuring equal outcomes for groups may reduce personalization for individuals.",
            "tradeoff": "Group fairness metrics (demographic parity) vs. individual utility",
            "resolution": "Use fairness constraints that allow individual variation while maintaining group-level fairness"
        },
        "popularity_vs_niche": {
            "conflict": "Recommending popular movies may improve overall metrics but reduce discovery of niche content.",
            "tradeoff": "Overall engagement vs. content creator diversity",
            "resolution": "Incorporate popularity debiasing and long-tail promotion"
        }
    }
    return conflicts


def consider_system_goals() -> Dict[str, Any]:
    """
    Step 5: Consider how fairness interacts with other system goals.
    """
    return {
        "profit_considerations": {
            "tension": "Fair recommendations may reduce engagement metrics that drive revenue",
            "mitigation": "Long-term user retention and trust may offset short-term engagement losses"
        },
        "engagement_metrics": {
            "tension": "Click-through rates may favor certain demographics",
            "mitigation": "Monitor engagement across demographics and adjust for bias"
        },
        "user_satisfaction": {
            "tension": "Fairness constraints may reduce perceived relevance",
            "mitigation": "Transparent communication about recommendation diversity goals"
        }
    }


# ============================================================================
# PART 2: FAIRNESS REQUIREMENTS
# ============================================================================

def define_fairness_requirements() -> List[Dict[str, Any]]:
    """
    Define two fairness requirements based on the analysis:
    1. System-level requirement
    2. Recommendation service-level requirement
    """
    return [
        {
            "id": "FR1",
            "level": "system",
            "name": "Demographic Parity in Recommendation Quality",
            "description": "The system should provide recommendation quality (measured by HitRate@K) that does not differ significantly across demographic groups (gender, age buckets).",
            "protected_attributes": ["gender", "age"],
            "measure": "HitRate@K_demographic_parity",
            "measure_description": "Ratio of minimum HitRate@K across demographic groups to maximum HitRate@K. Should be >= 0.85.",
            "justification": "Ensures that all user groups receive recommendations of comparable quality, preventing systematic disadvantage.",
            "assessment_method": "Compare HitRate@K across gender and age groups using telemetry data"
        },
        {
            "id": "FR2",
            "level": "recommendation_service",
            "name": "Equal Recommendation Diversity Across User Segments",
            "description": "The recommendation service should provide similar diversity (measured by intra-list diversity) in recommendations across different user segments, particularly across gender groups.",
            "protected_attributes": ["gender"],
            "measure": "Recommendation_Diversity_Parity",
            "measure_description": "Coefficient of variation of intra-list diversity across gender groups. Should be <= 0.15.",
            "justification": "Prevents echo chambers and ensures users from all groups have access to diverse content, not just popular/mainstream movies.",
            "assessment_method": "Calculate genre diversity in recommendations per user, then compare average diversity across gender groups"
        }
    ]


# ============================================================================
# PART 3: FAIRNESS ANALYSIS ON TELEMETRY DATA
# ============================================================================

def load_telemetry_events(days_back: int = 7) -> pd.DataFrame:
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


def load_user_demographics() -> pd.DataFrame:
    """Load user demographics from database."""
    if not DB_PATH.exists():
        return pd.DataFrame()
    
    conn = sqlite3.connect(str(DB_PATH))
    users_df = pd.read_sql_query("SELECT user_id, age, gender, occupation FROM users", conn)
    conn.close()
    
    return users_df


def analyze_fairness_requirement_1(telemetry_df: pd.DataFrame, users_df: pd.DataFrame) -> Dict[str, Any]:
    """
    Analyze FR1: Demographic Parity in Recommendation Quality
    
    Compares HitRate@K across demographic groups.
    """
    if telemetry_df.empty or users_df.empty:
        return {"error": "Insufficient data", "analysis": None}
    
    # Merge telemetry with user demographics
    telemetry_df['user_id'] = telemetry_df['user_id'].astype(str)
    users_df['user_id'] = users_df['user_id'].astype(str)
    merged = telemetry_df.merge(users_df, on='user_id', how='left')
    
    # Create age buckets
    def age_bucket(age):
        if pd.isna(age):
            return "unknown"
        age = int(age)
        if age <= 18:
            return "<=18"
        elif age <= 25:
            return "19-25"
        elif age <= 35:
            return "26-35"
        elif age <= 50:
            return "36-50"
        else:
            return "51+"
    
    merged['age_bucket'] = merged['age'].apply(age_bucket)
    
    # Track recommendations and watch events
    recommendations = merged[merged['type'] == 'recommendation'].copy()
    watches = merged[merged['type'] == 'watch'].copy()
    
    if recommendations.empty or watches.empty:
        return {"error": "Insufficient recommendation or watch data", "analysis": None}
    
    # Calculate HitRate@K per demographic group
    results = {}
    
    # By gender
    if 'gender' in merged.columns:
        gender_stats = {}
        for gender in merged['gender'].dropna().unique():
            gender_users = merged[merged['gender'] == gender]['user_id'].unique()
            gender_recs = recommendations[recommendations['user_id'].isin(gender_users)]
            gender_watches = watches[watches['user_id'].isin(gender_users)]
            
            # Match watches to recommendations (within 30 minutes)
            hits = 0
            total_recs = len(gender_recs)
            
            for _, rec in gender_recs.iterrows():
                rec_time = pd.to_datetime(rec['ts'])
                rec_movies = rec.get('movies', [])
                if not isinstance(rec_movies, list):
                    rec_movies = []
                
                user_watches = gender_watches[
                    (gender_watches['user_id'] == rec['user_id']) &
                    (pd.to_datetime(gender_watches['ts']) >= rec_time) &
                    (pd.to_datetime(gender_watches['ts']) <= rec_time + timedelta(minutes=30))
                ]
                
                if any(movie in rec_movies for movie in user_watches['movie_id'].values):
                    hits += 1
            
            hitrate = hits / total_recs if total_recs > 0 else 0
            gender_stats[gender] = {
                "hitrate": hitrate,
                "total_recommendations": total_recs,
                "hits": hits
            }
        
        results['by_gender'] = gender_stats
        
        # Calculate parity ratio
        if len(gender_stats) > 1:
            hitrates = [v['hitrate'] for v in gender_stats.values() if v['total_recommendations'] > 10]
            if hitrates:
                min_hr = min(hitrates)
                max_hr = max(hitrates)
                parity_ratio = min_hr / max_hr if max_hr > 0 else 0
                results['gender_parity_ratio'] = parity_ratio
                results['gender_parity_requirement_met'] = parity_ratio >= 0.85
    
    # By age bucket
    if 'age_bucket' in merged.columns:
        age_stats = {}
        for age_bucket in merged['age_bucket'].dropna().unique():
            age_users = merged[merged['age_bucket'] == age_bucket]['user_id'].unique()
            age_recs = recommendations[recommendations['user_id'].isin(age_users)]
            age_watches = watches[watches['user_id'].isin(age_users)]
            
            hits = 0
            total_recs = len(age_recs)
            
            for _, rec in age_recs.iterrows():
                rec_time = pd.to_datetime(rec['ts'])
                rec_movies = rec.get('movies', [])
                if not isinstance(rec_movies, list):
                    rec_movies = []
                
                user_watches = age_watches[
                    (age_watches['user_id'] == rec['user_id']) &
                    (pd.to_datetime(age_watches['ts']) >= rec_time) &
                    (pd.to_datetime(age_watches['ts']) <= rec_time + timedelta(minutes=30))
                ]
                
                if any(movie in rec_movies for movie in user_watches['movie_id'].values):
                    hits += 1
            
            hitrate = hits / total_recs if total_recs > 0 else 0
            age_stats[age_bucket] = {
                "hitrate": hitrate,
                "total_recommendations": total_recs,
                "hits": hits
            }
        
        results['by_age'] = age_stats
        
        # Calculate parity ratio
        if len(age_stats) > 1:
            hitrates = [v['hitrate'] for v in age_stats.values() if v['total_recommendations'] > 10]
            if hitrates:
                min_hr = min(hitrates)
                max_hr = max(hitrates)
                parity_ratio = min_hr / max_hr if max_hr > 0 else 0
                results['age_parity_ratio'] = parity_ratio
                results['age_parity_requirement_met'] = parity_ratio >= 0.85
    
    return {
        "requirement": "FR1: Demographic Parity in Recommendation Quality",
        "analysis": results,
        "timestamp": datetime.now().isoformat()
    }


def analyze_fairness_requirement_2(telemetry_df: pd.DataFrame, users_df: pd.DataFrame) -> Dict[str, Any]:
    """
    Analyze FR2: Equal Recommendation Diversity Across User Segments
    
    Compares recommendation diversity (genre diversity) across gender groups.
    """
    if telemetry_df.empty or users_df.empty:
        return {"error": "Insufficient data", "analysis": None}
    
    # This would require movie genre data, which we may not have in telemetry
    # For now, we'll use movie ID diversity as a proxy
    
    recommendations = telemetry_df[telemetry_df['type'] == 'recommendation'].copy()
    
    if recommendations.empty:
        return {"error": "No recommendation data", "analysis": None}
    
    # Merge with user demographics
    recommendations['user_id'] = recommendations['user_id'].astype(str)
    users_df['user_id'] = users_df['user_id'].astype(str)
    merged = recommendations.merge(users_df, on='user_id', how='left')
    
    # Calculate diversity per user (using unique movies recommended)
    def calculate_diversity(rec_list):
        if not isinstance(rec_list, list):
            return 0
        unique_movies = len(set(rec_list))
        total_movies = len(rec_list)
        return unique_movies / total_movies if total_movies > 0 else 0
    
    merged['diversity'] = merged['movies'].apply(calculate_diversity)
    
    results = {}
    
    # By gender
    if 'gender' in merged.columns:
        gender_diversity = merged.groupby('gender')['diversity'].agg(['mean', 'std', 'count'])
        results['by_gender'] = gender_diversity.to_dict()
        
        # Calculate coefficient of variation
        means = gender_diversity['mean']
        if len(means) > 1 and means.std() > 0:
            cv = means.std() / means.mean()
            results['gender_diversity_cv'] = cv
            results['gender_diversity_requirement_met'] = cv <= 0.15
    
    return {
        "requirement": "FR2: Equal Recommendation Diversity Across User Segments",
        "analysis": results,
        "timestamp": datetime.now().isoformat()
    }


def generate_fairness_report():
    """Generate comprehensive fairness analysis report."""
    print("=" * 80)
    print("FAIRNESS ANALYSIS REPORT")
    print("=" * 80)
    
    # Part 1: Systematic process
    print("\n1. FAIRNESS HARMS IDENTIFICATION")
    print("-" * 80)
    harms = identify_fairness_harms()
    for category, items in harms.items():
        print(f"\n{category.upper()}:")
        for item in items:
            print(f"  - {item}")
    
    print("\n\n2. DATA BIAS EXPLORATION")
    print("-" * 80)
    bias_analysis = explore_data_bias()
    print(f"Total users: {bias_analysis.get('total_users', 0)}")
    print(f"Total events: {bias_analysis.get('total_events', 0)}")
    for bias in bias_analysis.get('biases', []):
        print(f"\n{bias['type']}: {bias['description']}")
        if 'severity' in bias:
            print(f"  Severity: {bias['severity']}")
    
    print("\n\n3. PROTECTED ATTRIBUTES")
    print("-" * 80)
    protected = identify_protected_attributes()
    for attr in protected:
        print(f"\n{attr['attribute'].upper()}:")
        print(f"  Justification: {attr['justification']}")
        print(f"  Legal basis: {attr['legal_basis']}")
    
    print("\n\n4. FAIRNESS REQUIREMENTS")
    print("-" * 80)
    requirements = define_fairness_requirements()
    for req in requirements:
        print(f"\n{req['id']}: {req['name']}")
        print(f"  Level: {req['level']}")
        print(f"  Description: {req['description']}")
        print(f"  Measure: {req['measure']}")
        print(f"  Assessment: {req['assessment_method']}")
    
    # Part 2: Telemetry analysis
    print("\n\n5. TELEMETRY DATA ANALYSIS")
    print("-" * 80)
    
    telemetry_df = load_telemetry_events(days_back=7)
    users_df = load_user_demographics()
    
    if telemetry_df.empty:
        print("WARNING: No telemetry data found. Analysis cannot be completed.")
        return
    
    print(f"Loaded {len(telemetry_df)} telemetry events")
    print(f"Loaded {len(users_df)} user records")
    
    # Analyze FR1
    print("\n\nAnalyzing FR1: Demographic Parity in Recommendation Quality")
    print("-" * 80)
    fr1_results = analyze_fairness_requirement_1(telemetry_df, users_df)
    
    if 'error' not in fr1_results:
        analysis = fr1_results.get('analysis', {})
        
        if 'by_gender' in analysis:
            print("\nHitRate@K by Gender:")
            for gender, stats in analysis['by_gender'].items():
                print(f"  {gender}: {stats['hitrate']:.4f} (n={stats['total_recommendations']})")
        
        if 'gender_parity_ratio' in analysis:
            ratio = analysis['gender_parity_ratio']
            met = analysis.get('gender_parity_requirement_met', False)
            print(f"\nGender Parity Ratio: {ratio:.4f}")
            print(f"Requirement Met (>= 0.85): {met}")
        
        if 'by_age' in analysis:
            print("\nHitRate@K by Age Bucket:")
            for age, stats in analysis['by_age'].items():
                print(f"  {age}: {stats['hitrate']:.4f} (n={stats['total_recommendations']})")
        
        if 'age_parity_ratio' in analysis:
            ratio = analysis['age_parity_ratio']
            met = analysis.get('age_parity_requirement_met', False)
            print(f"\nAge Parity Ratio: {ratio:.4f}")
            print(f"Requirement Met (>= 0.85): {met}")
    else:
        print(f"Error: {fr1_results['error']}")
    
    # Save results
    output_file = REPORTS_DIR / f"fairness_analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    report_data = {
        "harms": harms,
        "bias_analysis": bias_analysis,
        "protected_attributes": protected,
        "requirements": requirements,
        "fr1_analysis": fr1_results,
        "timestamp": datetime.now().isoformat()
    }
    
    with open(output_file, 'w') as f:
        json.dump(report_data, f, indent=2)
    
    print(f"\n\nReport saved to: {output_file}")
    return report_data


if __name__ == "__main__":
    generate_fairness_report()

