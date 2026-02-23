#!/usr/bin/env python3
"""
One-click script to create mock data and run all Milestone 4 analyses.

Just run this script - it will:
1. Create mock telemetry data
2. Create mock database
3. Run all three analysis scripts
4. Show results
"""

import json
import sqlite3
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
import random
import sys
import os

# Add current directory to path
ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
TELEMETRY_DIR = DATA_DIR / "telemetry"
EVENTS_DIR = TELEMETRY_DIR / "events"
DB_PATH = DATA_DIR / "collected" / "movie_data.db"
REPORTS_DIR = ROOT_DIR / "reports"

# Create directories
DATA_DIR.mkdir(parents=True, exist_ok=True)
TELEMETRY_DIR.mkdir(parents=True, exist_ok=True)
EVENTS_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
(REPORTS_DIR / "fairness").mkdir(parents=True, exist_ok=True)
(REPORTS_DIR / "security").mkdir(parents=True, exist_ok=True)
(REPORTS_DIR / "feedback_loops").mkdir(parents=True, exist_ok=True)

print("="*80)
print("Milestone 4 Analysis - Mock Data Generator & Test Runner")
print("="*80)


def create_mock_database():
    """Create a mock database with user and event data."""
    print("\n[1/4] Creating mock database...")
    
    # Remove existing database to start fresh
    if DB_PATH.exists():
        DB_PATH.unlink()
    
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
    occupations = ['engineer', 'teacher', 'student', 'doctor', 'lawyer', 'artist', 'scientist']
    
    for i in range(200):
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
    genres_list = ['Action', 'Comedy', 'Drama', 'Horror', 'Sci-Fi', 'Romance', 'Thriller', 'Documentary']
    
    for i in range(100):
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
    base_time = datetime.now() - timedelta(days=14)
    
    for i in range(1000):
        user_id = str(100000 + random.randint(0, 199))
        movie_id = f"movie_{random.randint(0, 99):03d}"
        event_type = random.choice(['watch', 'rating'])
        
        if event_type == 'rating':
            rating = random.randint(1, 5)
            minute = None
        else:
            rating = None
            minute = random.randint(1, 120)
        
        timestamp = (base_time + timedelta(
            days=random.randint(0, 13),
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
    print(f"✓ Created database: {DB_PATH}")
    print(f"  - {len(users)} users")
    print(f"  - {len(movies)} movies")
    print(f"  - {len(events)} events")


def create_mock_telemetry():
    """Create mock telemetry JSONL files."""
    print("\n[2/4] Creating mock telemetry data...")
    
    # Clear existing files
    for file in EVENTS_DIR.glob("*.jsonl"):
        file.unlink()
    
    # Create data for the last 14 days
    base_time = datetime.now() - timedelta(days=14)
    total_events = 0
    
    for day_offset in range(14):
        date = (base_time + timedelta(days=day_offset)).date()
        file_path = EVENTS_DIR / f"{date}.jsonl"
        
        events = []
        
        # Recommendation events (vary by day to show trends)
        num_recs = 80 + int(10 * (day_offset / 14))  # Slight increase over time
        for i in range(num_recs):
            user_id = str(100000 + random.randint(0, 199))
            # Create some popular movies that get recommended more
            popular_movies = [f"movie_{i:03d}" for i in range(20)]  # Top 20 are popular
            other_movies = [f"movie_{i:03d}" for i in range(20, 100)]
            # 70% chance of popular movie
            if random.random() < 0.7:
                movies = random.sample(popular_movies, min(20, len(popular_movies)))
            else:
                movies = random.sample(other_movies, min(20, len(other_movies)))
            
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
        
        # Watch events (some correlate with recommendations)
        for i in range(150):
            user_id = str(100000 + random.randint(0, 199))
            # 60% watch recommended movies (popular ones)
            if random.random() < 0.6:
                movie_id = f"movie_{random.randint(0, 19):03d}"  # Popular
            else:
                movie_id = f"movie_{random.randint(20, 99):03d}"  # Less popular
            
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
        for i in range(60):
            user_id = str(100000 + random.randint(0, 199))
            movie_id = f"movie_{random.randint(0, 99):03d}"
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
        
        total_events += len(events)
    
    print(f"✓ Created {14} telemetry files in {EVENTS_DIR}")
    print(f"  - Total events: {total_events}")


def run_analysis(script_name, display_name):
    """Run an analysis script."""
    print(f"\n[3/4] Running {display_name}...")
    
    # Change to analysis directory
    analysis_dir = Path(__file__).parent
    original_dir = os.getcwd()
    os.chdir(analysis_dir)
    
    try:
        # Import and run
        if script_name == "fairness_analysis":
            import fairness_analysis
            fairness_analysis.generate_fairness_report()
        elif script_name == "security_analysis":
            import security_analysis
            security_analysis.generate_security_report()
        elif script_name == "feedback_loop_analysis":
            import feedback_loop_analysis
            feedback_loop_analysis.generate_feedback_loop_report()
        
        print(f"✓ {display_name} completed")
        return True
    except Exception as e:
        print(f"✗ {display_name} failed: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        os.chdir(original_dir)


def show_results():
    """Show summary of generated reports."""
    print("\n[4/4] Checking results...")
    
    results = {
        "Fairness": list((REPORTS_DIR / "fairness").glob("fairness_analysis_*.json")),
        "Security": list((REPORTS_DIR / "security").glob("security_analysis_*.json")),
        "Feedback Loops": list((REPORTS_DIR / "feedback_loops").glob("feedback_loop_analysis_*.json"))
    }
    
    print("\n" + "="*80)
    print("RESULTS SUMMARY")
    print("="*80)
    
    for category, files in results.items():
        if files:
            latest = max(files, key=lambda p: p.stat().st_mtime)
            size = latest.stat().st_size
            print(f"\n✓ {category}:")
            print(f"  Latest report: {latest.name}")
            print(f"  Size: {size:,} bytes")
        else:
            print(f"\n✗ {category}: No reports found")
    
    print("\n" + "="*80)
    print("All analyses complete!")
    print("="*80)
    print("\nReports are saved in:")
    print(f"  - Fairness: {REPORTS_DIR / 'fairness'}")
    print(f"  - Security: {REPORTS_DIR / 'security'}")
    print(f"  - Feedback Loops: {REPORTS_DIR / 'feedback_loops'}")
    print("\nSee MILESTONE4_REPORT.md for the comprehensive report.")


def main():
    """Main execution."""
    try:
        # Step 1: Create mock database
        create_mock_database()
        
        # Step 2: Create mock telemetry
        create_mock_telemetry()
        
        # Step 3: Run analyses
        print("\n" + "="*80)
        print("Running Analyses")
        print("="*80)
        
        run_analysis("fairness_analysis", "Fairness Analysis")
        run_analysis("security_analysis", "Security Analysis")
        run_analysis("feedback_loop_analysis", "Feedback Loop Analysis")
        
        # Step 4: Show results
        show_results()
        
        return 0
    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())


