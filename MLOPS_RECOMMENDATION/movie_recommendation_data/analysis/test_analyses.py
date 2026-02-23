#!/usr/bin/env python3
"""
Test script for Milestone 4 analysis scripts.

This script:
1. Creates mock telemetry data if needed
2. Creates mock database if needed
3. Runs all three analysis scripts
4. Verifies outputs are generated
"""

import json
import sqlite3
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
import random
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
TELEMETRY_DIR = DATA_DIR / "telemetry"
EVENTS_DIR = TELEMETRY_DIR / "events"
DB_PATH = DATA_DIR / "collected" / "movie_data.db"

# Create directories
DATA_DIR.mkdir(parents=True, exist_ok=True)
TELEMETRY_DIR.mkdir(parents=True, exist_ok=True)
EVENTS_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def create_mock_database():
    """Create a mock database with user and event data."""
    print("Creating mock database...")
    
    conn = sqlite3.connect(str(DB_PATH))
    cursor = conn.cursor()
    
    # Create users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            age INTEGER,
            gender TEXT,
            occupation TEXT,
            zip_code TEXT,
            raw_data TEXT,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create events table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            movie_id TEXT,
            event_type TEXT,
            rating INTEGER,
            minute INTEGER,
            timestamp TEXT,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        )
    ''')
    
    # Create movies table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS movies (
            movie_id TEXT PRIMARY KEY,
            title TEXT,
            genres TEXT,
            release_date TEXT,
            vote_average REAL,
            vote_count INTEGER,
            popularity REAL,
            overview TEXT,
            imdb_id TEXT,
            tmdb_id TEXT,
            raw_data TEXT,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Insert mock users
    users = []
    genders = ['M', 'F', 'Other']
    occupations = ['engineer', 'teacher', 'student', 'doctor', 'lawyer']
    
    for i in range(100):
        user_id = str(100000 + i)
        users.append((
            user_id,
            random.randint(18, 65),
            random.choice(genders),
            random.choice(occupations),
            f"{random.randint(10000, 99999)}"
        ))
    
    cursor.executemany(
        'INSERT OR REPLACE INTO users (user_id, age, gender, occupation, zip_code) VALUES (?, ?, ?, ?, ?)',
        users
    )
    
    # Insert mock movies
    movies = []
    genres_list = ['Action', 'Comedy', 'Drama', 'Horror', 'Sci-Fi', 'Romance']
    
    for i in range(50):
        movie_id = f"movie_{i:03d}"
        movies.append((
            movie_id,
            f"Movie {i}",
            random.choice(genres_list),
            f"2020-{random.randint(1,12):02d}-{random.randint(1,28):02d}",
            random.uniform(3.0, 5.0),
            random.randint(10, 1000),
            random.uniform(1.0, 10.0)
        ))
    
    cursor.executemany(
        'INSERT OR REPLACE INTO movies (movie_id, title, genres, release_date, vote_average, vote_count, popularity) VALUES (?, ?, ?, ?, ?, ?, ?)',
        movies
    )
    
    # Insert mock events
    events = []
    base_time = datetime.now() - timedelta(days=7)
    
    for i in range(500):
        user_id = str(100000 + random.randint(0, 99))
        movie_id = f"movie_{random.randint(0, 49):03d}"
        event_type = random.choice(['watch', 'rating', 'recommendation'])
        
        if event_type == 'rating':
            rating = random.randint(1, 5)
            minute = None
        elif event_type == 'watch':
            rating = None
            minute = random.randint(1, 120)
        else:
            rating = None
            minute = None
        
        timestamp = (base_time + timedelta(
            days=random.randint(0, 6),
            hours=random.randint(0, 23),
            minutes=random.randint(0, 59)
        )).isoformat()
        
        events.append((
            user_id,
            movie_id,
            event_type,
            rating,
            minute,
            timestamp
        ))
    
    cursor.executemany(
        'INSERT INTO events (user_id, movie_id, event_type, rating, minute, timestamp) VALUES (?, ?, ?, ?, ?, ?)',
        events
    )
    
    conn.commit()
    conn.close()
    print(f"✓ Created mock database with {len(users)} users, {len(movies)} movies, {len(events)} events")


def create_mock_telemetry():
    """Create mock telemetry JSONL files."""
    print("Creating mock telemetry data...")
    
    # Create data for the last 7 days
    base_time = datetime.now() - timedelta(days=7)
    
    for day_offset in range(7):
        date = (base_time + timedelta(days=day_offset)).date()
        file_path = EVENTS_DIR / f"{date}.jsonl"
        
        events = []
        
        # Recommendation events
        for i in range(50):
            user_id = str(100000 + random.randint(0, 99))
            movies = [f"movie_{random.randint(0, 49):03d}" for _ in range(20)]
            timestamp = (base_time + timedelta(
                days=day_offset,
                hours=random.randint(0, 23),
                minutes=random.randint(0, 59),
                seconds=random.randint(0, 59)
            )).isoformat() + "Z"
            
            events.append({
                "type": "recommendation",
                "ts": timestamp,
                "user_id": user_id,
                "status": 200,
                "movies": movies,
                "response_time_ms": random.randint(50, 200),
                "model_id": "test_model"
            })
        
        # Watch events
        for i in range(100):
            user_id = str(100000 + random.randint(0, 99))
            movie_id = f"movie_{random.randint(0, 49):03d}"
            timestamp = (base_time + timedelta(
                days=day_offset,
                hours=random.randint(0, 23),
                minutes=random.randint(0, 59),
                seconds=random.randint(0, 59)
            )).isoformat() + "Z"
            
            events.append({
                "type": "watch",
                "ts": timestamp,
                "user_id": user_id,
                "movie_id": movie_id,
                "minute": random.randint(1, 120)
            })
        
        # Rating events
        for i in range(50):
            user_id = str(100000 + random.randint(0, 99))
            movie_id = f"movie_{random.randint(0, 49):03d}"
            timestamp = (base_time + timedelta(
                days=day_offset,
                hours=random.randint(0, 23),
                minutes=random.randint(0, 59),
                seconds=random.randint(0, 59)
            )).isoformat() + "Z"
            
            events.append({
                "type": "rating",
                "ts": timestamp,
                "user_id": user_id,
                "movie_id": movie_id,
                "rating": random.randint(1, 5)
            })
        
        # Write to file
        with open(file_path, 'w') as f:
            for event in events:
                f.write(json.dumps(event) + '\n')
        
        print(f"✓ Created {file_path} with {len(events)} events")


def test_fairness_analysis():
    """Test fairness analysis script."""
    print("\n" + "="*80)
    print("Testing Fairness Analysis")
    print("="*80)
    
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        import fairness_analysis
        result = fairness_analysis.generate_fairness_report()
        
        # Check if report was generated
        reports_dir = ROOT_DIR / "reports" / "fairness"
        reports = list(reports_dir.glob("fairness_analysis_*.json"))
        
        if reports:
            print(f"✓ Fairness analysis completed")
            print(f"  Generated report: {reports[-1]}")
            return True
        else:
            print("✗ No report generated")
            return False
    except Exception as e:
        print(f"✗ Fairness analysis failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_security_analysis():
    """Test security analysis script."""
    print("\n" + "="*80)
    print("Testing Security Analysis")
    print("="*80)
    
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        import security_analysis
        result = security_analysis.generate_security_report()
        
        # Check if report was generated
        reports_dir = ROOT_DIR / "reports" / "security"
        reports = list(reports_dir.glob("security_analysis_*.json"))
        
        if reports:
            print(f"✓ Security analysis completed")
            print(f"  Generated report: {reports[-1]}")
            return True
        else:
            print("✗ No report generated")
            return False
    except Exception as e:
        print(f"✗ Security analysis failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_feedback_loop_analysis():
    """Test feedback loop analysis script."""
    print("\n" + "="*80)
    print("Testing Feedback Loop Analysis")
    print("="*80)
    
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        import feedback_loop_analysis
        result = feedback_loop_analysis.generate_feedback_loop_report()
        
        # Check if report was generated
        reports_dir = ROOT_DIR / "reports" / "feedback_loops"
        reports = list(reports_dir.glob("feedback_loop_analysis_*.json"))
        
        if reports:
            print(f"✓ Feedback loop analysis completed")
            print(f"  Generated report: {reports[-1]}")
            return True
        else:
            print("✗ No report generated")
            return False
    except Exception as e:
        print(f"✗ Feedback loop analysis failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all tests."""
    print("="*80)
    print("Milestone 4 Analysis Test Suite")
    print("="*80)
    
    # Check if data exists, create if not
    if not DB_PATH.exists():
        print("\nNo database found. Creating mock database...")
        create_mock_database()
    else:
        print(f"\n✓ Database exists: {DB_PATH}")
    
    telemetry_files = list(EVENTS_DIR.glob("*.jsonl"))
    if not telemetry_files:
        print("\nNo telemetry files found. Creating mock telemetry data...")
        create_mock_telemetry()
    else:
        print(f"\n✓ Found {len(telemetry_files)} telemetry files")
    
    # Run tests
    results = []
    
    results.append(("Fairness Analysis", test_fairness_analysis()))
    results.append(("Security Analysis", test_security_analysis()))
    results.append(("Feedback Loop Analysis", test_feedback_loop_analysis()))
    
    # Summary
    print("\n" + "="*80)
    print("Test Summary")
    print("="*80)
    
    for name, passed in results:
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"{status}: {name}")
    
    all_passed = all(result[1] for result in results)
    
    if all_passed:
        print("\n✓ All tests passed!")
        return 0
    else:
        print("\n✗ Some tests failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())

