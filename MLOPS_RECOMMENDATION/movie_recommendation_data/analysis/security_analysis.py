#!/usr/bin/env python3
"""
Security Analysis for Movie Recommendation System

This script performs threat modeling and security analysis:
1. Threat modeling process
2. Identification of security risks
3. Analysis of telemetry data for attack detection
"""

import json
import sqlite3
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional, Any
from collections import defaultdict, Counter
import matplotlib.pyplot as plt
import seaborn as sns

# Set up paths
ROOT_DIR = Path(__file__).resolve().parents[1]
TELEMETRY_DIR = ROOT_DIR / "data" / "telemetry"
EVENTS_DIR = TELEMETRY_DIR / "events"
DB_PATH = ROOT_DIR / "data" / "collected" / "movie_data.db"
REPORTS_DIR = ROOT_DIR / "reports" / "security"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# Configure plotting
sns.set_style("whitegrid")
plt.rcParams['figure.figsize'] = (12, 6)


# ============================================================================
# PART 1: THREAT MODELING PROCESS
# ============================================================================

def create_data_flow_diagram() -> Dict[str, List[str]]:
    """
    Create a data flow diagram for threat modeling.
    
    Maps data flows through the system to identify attack surfaces.
    """
    return {
        "external_inputs": [
            "Kafka event stream (recommendation requests, watches, ratings)",
            "User API requests to /recommend/<user_id>",
            "Admin API requests to /admin/reload-model",
            "Model training data from database"
        ],
        "internal_components": [
            "Load balancer (routing, A/B testing)",
            "Recommendation service (serve.py)",
            "Model inference (MatrixFactorizationModel, HybridModel)",
            "Telemetry collector (Kafka consumer)",
            "Model registry (model_registry.json)",
            "SQLite database (movie_data.db)"
        ],
        "data_stores": [
            "SQLite database (user data, movie data, events)",
            "Model files (.pkl files)",
            "Telemetry JSONL files",
            "Model registry JSON"
        ],
        "outputs": [
            "Recommendation responses (movie IDs)",
            "Prometheus metrics",
            "Telemetry logs"
        ]
    }


def identify_attack_surfaces() -> List[Dict[str, Any]]:
    """
    Identify attack surfaces based on data flow.
    """
    return [
        {
            "component": "Recommendation API",
            "attack_surface": "HTTP endpoint /recommend/<user_id>",
            "threats": [
                "Injection attacks via user_id parameter",
                "Rate limiting bypass",
                "Model extraction attacks",
                "Recommendation manipulation"
            ],
            "data_flow": "External → Load Balancer → Recommendation Service → Model"
        },
        {
            "component": "Model Inference",
            "attack_surface": "Model.predict() and Model.recommend() methods",
            "threats": [
                "Adversarial input manipulation",
                "Model inversion attacks",
                "Membership inference attacks",
                "Model extraction via API queries"
            ],
            "data_flow": "User ID → Model → Recommendations"
        },
        {
            "component": "Kafka Consumer",
            "attack_surface": "Telemetry collection from Kafka",
            "threats": [
                "Malicious event injection",
                "Data poisoning attacks",
                "Replay attacks"
            ],
            "data_flow": "Kafka → Telemetry Collector → Database"
        },
        {
            "component": "Model Registry",
            "attack_surface": "Model file storage and loading",
            "threats": [
                "Model file tampering",
                "Malicious model injection",
                "Model registry manipulation"
            ],
            "data_flow": "File System → Model Loader → Inference"
        },
        {
            "component": "Admin Endpoints",
            "attack_surface": "/admin/reload-model, /admin/ab-test",
            "threats": [
                "Unauthorized model reload",
                "A/B test manipulation",
                "Privilege escalation"
            ],
            "data_flow": "Admin Request → Service → Model Registry"
        }
    ]


def threat_modeling_analysis() -> Dict[str, Any]:
    """
    Perform systematic threat modeling using STRIDE framework.
    """
    threats = {
        "Spoofing": [
            {
                "threat": "User ID spoofing in recommendation requests",
                "component": "Recommendation API",
                "impact": "Medium - Could lead to recommendation manipulation",
                "mitigation": "User authentication, request signing"
            },
            {
                "threat": "Model ID spoofing in telemetry",
                "component": "Telemetry System",
                "impact": "Low - Could affect metrics accuracy",
                "mitigation": "Model ID validation, cryptographic signatures"
            }
        ],
        "Tampering": [
            {
                "threat": "Model file tampering",
                "component": "Model Registry",
                "impact": "High - Could inject malicious models",
                "mitigation": "File integrity checks, read-only model storage"
            },
            {
                "threat": "Telemetry data tampering",
                "component": "Kafka Consumer",
                "impact": "Medium - Could poison training data",
                "mitigation": "Data validation, immutable logs"
            }
        ],
        "Repudiation": [
            {
                "threat": "Denial of malicious recommendations",
                "component": "Recommendation Service",
                "impact": "Low - Accountability issues",
                "mitigation": "Comprehensive logging, audit trails"
            }
        ],
        "Information Disclosure": [
            {
                "threat": "Model extraction via API queries",
                "component": "Model Inference",
                "impact": "High - Intellectual property theft",
                "mitigation": "Rate limiting, query complexity limits, output perturbation"
            },
            {
                "threat": "User data leakage in logs",
                "component": "Telemetry System",
                "impact": "High - Privacy violation",
                "mitigation": "Data anonymization, PII filtering"
            }
        ],
        "Denial of Service": [
            {
                "threat": "API endpoint flooding",
                "component": "Recommendation API",
                "impact": "High - Service unavailability",
                "mitigation": "Rate limiting, request throttling, circuit breakers"
            },
            {
                "threat": "Model inference overload",
                "component": "Model Inference",
                "impact": "High - Performance degradation",
                "mitigation": "Request queuing, timeout limits"
            }
        ],
        "Elevation of Privilege": [
            {
                "threat": "Unauthorized admin access",
                "component": "Admin Endpoints",
                "impact": "High - System compromise",
                "mitigation": "Authentication, authorization, API keys"
            }
        ]
    }
    
    return threats


# ============================================================================
# PART 2: SECURITY ISSUES IDENTIFICATION
# ============================================================================

def identify_security_issues() -> List[Dict[str, Any]]:
    """
    Identify two specific security issues:
    1. One at component level (recommendation model)
    2. One at system level
    """
    return [
        {
            "id": "SEC1",
            "level": "component",
            "name": "Model Extraction Attack on Recommendation Service",
            "description": "An attacker could query the recommendation API repeatedly with different user IDs to extract the underlying recommendation model. By observing recommendation patterns, an attacker could reconstruct the model's behavior and potentially the model parameters.",
            "component": "Recommendation Model (MatrixFactorizationModel)",
            "attack_vector": "Repeated API queries with systematic user IDs",
            "impact": "High - Intellectual property theft, model replication",
            "exploitability": "Medium - Requires many queries but no special access",
            "affected_endpoints": ["/recommend/<user_id>"],
            "evidence_indicators": [
                "Unusually high request rate from single IP",
                "Systematic user ID patterns (sequential, etc.)",
                "Repeated queries for same user IDs",
                "Queries covering large user ID space"
            ]
        },
        {
            "id": "SEC2",
            "level": "system",
            "name": "Data Poisoning Attack via Telemetry Injection",
            "description": "An attacker could inject malicious events into the Kafka stream (or manipulate telemetry collection) to poison the training data. This could cause the model to learn biased patterns or be manipulated to recommend specific content.",
            "component": "Data Collection System (Kafka Consumer → Database)",
            "attack_vector": "Injection of fake watch/rating events into Kafka stream",
            "impact": "High - Model corruption, biased recommendations",
            "exploitability": "Low - Requires Kafka access, but possible if Kafka is compromised",
            "affected_components": ["Kafka Consumer", "Data Collection System", "Training Pipeline"],
            "evidence_indicators": [
                "Sudden spike in events from specific users",
                "Unusual rating patterns (all 5s or all 1s)",
                "Events from non-existent users",
                "Temporal anomalies in event distribution",
                "Correlation between suspicious events and model performance degradation"
            ]
        }
    ]


# ============================================================================
# PART 3: SECURITY ANALYSIS ON TELEMETRY DATA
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


def detect_model_extraction_attack(telemetry_df: pd.DataFrame) -> Dict[str, Any]:
    """
    Detect SEC1: Model Extraction Attack
    
    Looks for patterns indicating systematic model extraction attempts.
    """
    if telemetry_df.empty:
        return {"error": "No telemetry data", "attack_detected": False}
    
    recommendations = telemetry_df[telemetry_df['type'] == 'recommendation'].copy()
    
    if recommendations.empty:
        return {"error": "No recommendation data", "attack_detected": False}
    
    # Convert timestamps
    recommendations['ts'] = pd.to_datetime(recommendations['ts'], errors='coerce')
    recommendations = recommendations.dropna(subset=['ts'])
    
    # Group by user_id to find suspicious patterns
    user_stats = recommendations.groupby('user_id').agg({
        'ts': ['count', 'min', 'max'],
        'response_time_ms': 'mean'
    }).reset_index()
    user_stats.columns = ['user_id', 'request_count', 'first_request', 'last_request', 'avg_response_time']
    user_stats['request_duration'] = (user_stats['last_request'] - user_stats['first_request']).dt.total_seconds()
    user_stats['requests_per_second'] = user_stats['request_count'] / (user_stats['request_duration'] + 1)
    
    # Indicators of model extraction:
    # 1. High request rate
    high_rate_threshold = user_stats['requests_per_second'].quantile(0.95)
    high_rate_users = user_stats[user_stats['requests_per_second'] > high_rate_threshold]
    
    # 2. Many requests from single user
    high_count_threshold = user_stats['request_count'].quantile(0.95)
    high_count_users = user_stats[user_stats['request_count'] > high_count_threshold]
    
    # 3. Sequential user IDs (indicating systematic exploration)
    def is_sequential(user_id):
        try:
            uid_int = int(user_id)
            # Check if nearby user IDs also made requests
            nearby_users = recommendations[
                recommendations['user_id'].astype(str).str.isdigit() &
                (pd.to_numeric(recommendations['user_id'], errors='coerce').between(uid_int - 10, uid_int + 10))
            ]['user_id'].nunique()
            return nearby_users > 5
        except:
            return False
    
    user_stats['is_sequential'] = user_stats['user_id'].apply(is_sequential)
    sequential_users = user_stats[user_stats['is_sequential'] == True]
    
    # Combine indicators
    suspicious_users = pd.concat([
        high_rate_users,
        high_count_users,
        sequential_users
    ]).drop_duplicates(subset=['user_id'])
    
    # Calculate attack score
    attack_score = len(suspicious_users) / len(user_stats) if len(user_stats) > 0 else 0
    
    return {
        "attack_detected": attack_score > 0.01,  # More than 1% suspicious users
        "attack_score": attack_score,
        "suspicious_user_count": len(suspicious_users),
        "total_users": len(user_stats),
        "indicators": {
            "high_rate_users": len(high_rate_users),
            "high_count_users": len(high_count_users),
            "sequential_users": len(sequential_users)
        },
        "suspicious_users": suspicious_users[['user_id', 'request_count', 'requests_per_second']].to_dict('records')[:10]  # Top 10
    }


def detect_data_poisoning_attack(telemetry_df: pd.DataFrame) -> Dict[str, Any]:
    """
    Detect SEC2: Data Poisoning Attack
    
    Looks for patterns indicating malicious data injection.
    """
    if telemetry_df.empty:
        return {"error": "No telemetry data", "attack_detected": False}
    
    # Analyze rating events for anomalies
    ratings = telemetry_df[telemetry_df['type'] == 'rating'].copy()
    watches = telemetry_df[telemetry_df['type'] == 'watch'].copy()
    
    indicators = {}
    attack_score = 0.0
    
    # Indicator 1: Unusual rating patterns
    if not ratings.empty:
        # Check for users with extreme rating patterns (all 5s or all 1s)
        user_ratings = ratings.groupby('user_id')['rating'].agg(['mean', 'std', 'count'])
        extreme_raters = user_ratings[
            ((user_ratings['mean'] >= 4.8) | (user_ratings['mean'] <= 1.2)) &
            (user_ratings['count'] >= 10) &
            (user_ratings['std'] < 0.5)  # Low variance = consistent extreme ratings
        ]
        indicators['extreme_raters'] = len(extreme_raters)
        attack_score += min(len(extreme_raters) / 100, 0.3)  # Cap at 0.3
    
    # Indicator 2: Sudden spike in events
    if not telemetry_df.empty:
        telemetry_df['ts'] = pd.to_datetime(telemetry_df['ts'], errors='coerce')
        telemetry_df = telemetry_df.dropna(subset=['ts'])
        telemetry_df['hour'] = telemetry_df['ts'].dt.floor('H')
        
        hourly_counts = telemetry_df.groupby('hour').size()
        if len(hourly_counts) > 1:
            mean_count = hourly_counts.mean()
            std_count = hourly_counts.std()
            spike_threshold = mean_count + 3 * std_count
            spikes = hourly_counts[hourly_counts > spike_threshold]
            indicators['event_spikes'] = len(spikes)
            attack_score += min(len(spikes) / 10, 0.2)  # Cap at 0.2
    
    # Indicator 3: Unusual user behavior (new users with many events)
    if not telemetry_df.empty:
        user_event_counts = telemetry_df.groupby('user_id').size()
        high_activity_threshold = user_event_counts.quantile(0.99)
        high_activity_users = user_event_counts[user_event_counts > high_activity_threshold]
        indicators['high_activity_new_users'] = len(high_activity_users)
        attack_score += min(len(high_activity_users) / 50, 0.2)  # Cap at 0.2
    
    # Indicator 4: Temporal anomalies (events outside normal hours, if applicable)
    # This would require domain knowledge of expected patterns
    
    # Indicator 5: Correlation between suspicious ratings and watches
    if not ratings.empty and not watches.empty:
        # Check for users who rate many movies they just watched (potential manipulation)
        ratings['ts'] = pd.to_datetime(ratings['ts'], errors='coerce')
        watches['ts'] = pd.to_datetime(watches['ts'], errors='coerce')
        
        suspicious_correlations = 0
        for user_id in ratings['user_id'].unique()[:100]:  # Sample for performance
            user_ratings = ratings[ratings['user_id'] == user_id]
            user_watches = watches[watches['user_id'] == user_id]
            
            if len(user_ratings) > 5 and len(user_watches) > 5:
                # Check if ratings immediately follow watches (within 1 minute)
                for _, rating in user_ratings.iterrows():
                    nearby_watches = user_watches[
                        (user_watches['movie_id'] == rating['movie_id']) &
                        (user_watches['ts'] >= rating['ts'] - timedelta(minutes=1)) &
                        (user_watches['ts'] <= rating['ts'] + timedelta(minutes=1))
                    ]
                    if len(nearby_watches) > 0:
                        suspicious_correlations += 1
                        break
        
        indicators['suspicious_rating_watch_correlations'] = suspicious_correlations
        attack_score += min(suspicious_correlations / 20, 0.3)  # Cap at 0.3
    
    attack_score = min(attack_score, 1.0)  # Cap total at 1.0
    
    return {
        "attack_detected": attack_score > 0.3,  # Threshold for detection
        "attack_score": attack_score,
        "indicators": indicators,
        "timestamp": datetime.now().isoformat()
    }


def generate_security_report():
    """Generate comprehensive security analysis report."""
    print("=" * 80)
    print("SECURITY ANALYSIS REPORT")
    print("=" * 80)
    
    # Part 1: Threat Modeling
    print("\n1. DATA FLOW DIAGRAM")
    print("-" * 80)
    data_flow = create_data_flow_diagram()
    for category, items in data_flow.items():
        print(f"\n{category.replace('_', ' ').upper()}:")
        for item in items:
            print(f"  - {item}")
    
    print("\n\n2. ATTACK SURFACES")
    print("-" * 80)
    surfaces = identify_attack_surfaces()
    for surface in surfaces:
        print(f"\n{surface['component']}:")
        print(f"  Surface: {surface['attack_surface']}")
        print(f"  Data Flow: {surface['data_flow']}")
        print(f"  Threats:")
        for threat in surface['threats']:
            print(f"    - {threat}")
    
    print("\n\n3. THREAT MODELING (STRIDE)")
    print("-" * 80)
    threats = threat_modeling_analysis()
    for category, threat_list in threats.items():
        print(f"\n{category}:")
        for threat in threat_list:
            print(f"  Threat: {threat['threat']}")
            print(f"    Component: {threat['component']}")
            print(f"    Impact: {threat['impact']}")
            print(f"    Mitigation: {threat['mitigation']}")
    
    print("\n\n4. IDENTIFIED SECURITY ISSUES")
    print("-" * 80)
    issues = identify_security_issues()
    for issue in issues:
        print(f"\n{issue['id']}: {issue['name']}")
        print(f"  Level: {issue['level']}")
        print(f"  Description: {issue['description']}")
        print(f"  Impact: {issue['impact']}")
        print(f"  Exploitability: {issue['exploitability']}")
        print(f"  Evidence Indicators:")
        for indicator in issue['evidence_indicators']:
            print(f"    - {indicator}")
    
    # Part 2: Telemetry Analysis
    print("\n\n5. TELEMETRY DATA ANALYSIS")
    print("-" * 80)
    
    telemetry_df = load_telemetry_events(days_back=7)
    
    if telemetry_df.empty:
        print("WARNING: No telemetry data found. Attack detection cannot be completed.")
        return
    
    print(f"Loaded {len(telemetry_df)} telemetry events")
    
    # Analyze SEC1: Model Extraction
    print("\n\nAnalyzing SEC1: Model Extraction Attack")
    print("-" * 80)
    sec1_results = detect_model_extraction_attack(telemetry_df)
    
    if 'error' not in sec1_results:
        print(f"Attack Detected: {sec1_results['attack_detected']}")
        print(f"Attack Score: {sec1_results['attack_score']:.4f}")
        print(f"Suspicious Users: {sec1_results['suspicious_user_count']} / {sec1_results['total_users']}")
        print("\nIndicators:")
        for key, value in sec1_results['indicators'].items():
            print(f"  {key}: {value}")
    else:
        print(f"Error: {sec1_results['error']}")
    
    # Analyze SEC2: Data Poisoning
    print("\n\nAnalyzing SEC2: Data Poisoning Attack")
    print("-" * 80)
    sec2_results = detect_data_poisoning_attack(telemetry_df)
    
    if 'error' not in sec2_results:
        print(f"Attack Detected: {sec2_results['attack_detected']}")
        print(f"Attack Score: {sec2_results['attack_score']:.4f}")
        print("\nIndicators:")
        for key, value in sec2_results['indicators'].items():
            print(f"  {key}: {value}")
    else:
        print(f"Error: {sec2_results['error']}")
    
    # Save results
    output_file = REPORTS_DIR / f"security_analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    report_data = {
        "data_flow": data_flow,
        "attack_surfaces": surfaces,
        "threat_modeling": threats,
        "security_issues": issues,
        "sec1_analysis": sec1_results,
        "sec2_analysis": sec2_results,
        "timestamp": datetime.now().isoformat()
    }
    
    with open(output_file, 'w') as f:
        json.dump(report_data, f, indent=2)
    
    print(f"\n\nReport saved to: {output_file}")
    return report_data


if __name__ == "__main__":
    generate_security_report()

