"""
Pytest configuration and shared fixtures

These fixtures provide realistic sample data that matches the actual data formats
used in the movie recommendation pipeline.
"""
import pytest
import pandas as pd
import numpy as np
from pathlib import Path
import tempfile
import sqlite3


@pytest.fixture
def sample_interactions_df():
    """
    Sample interaction data matching the actual CSV format:
    user_id,movie_id,score,event_type,timestamp
    
    Real data looks like:
    119750,capote+2005,1,watch,2025-07-25T15:14:41
    """
    return pd.DataFrame({
        'user_id': [119750, 119750, 119750, 125689, 125689, 125689, 130512, 130512, 130512, 140123, 140123, 150456, 150456, 160789, 160789],
        'movie_id': [
            'capote+2005', 'braveheart+1995', 'the+sixth+sense+1999',
            'capote+2005', 'fight+club+1999', 'pulp+fiction+1994',
            'the+matrix+1999', 'inception+2010', 'interstellar+2014',
            'capote+2005', 'the+dark+knight+2008', 'forrest+gump+1994',
            'goodfellas+1990', 'pulp+fiction+1994', 'the+godfather+1972'
        ],
        'score': [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1],
        'timestamp': pd.date_range('2024-01-01', periods=15)
    })


@pytest.fixture
def sample_movies_df():
    """
    Sample movie metadata matching actual format:
    movie_id,title,genres,release_date,vote_average,vote_count,popularity,...
    
    Note: genres are pipe-separated like "Action|Drama"
    IMPORTANT: Must include ALL movies from sample_interactions_df for hybrid model tests
    """
    return pd.DataFrame({
        'movie_id': [
            'capote+2005', 'braveheart+1995', 'the+sixth+sense+1999', 
            'fight+club+1999', 'pulp+fiction+1994', 'the+matrix+1999',
            'inception+2010', 'interstellar+2014', 'the+dark+knight+2008',
            'forrest+gump+1994', 'goodfellas+1990', 'the+godfather+1972'
        ],
        'title': [
            'Capote', 'Braveheart', 'The Sixth Sense', 
            'Fight Club', 'Pulp Fiction', 'The Matrix',
            'Inception', 'Interstellar', 'The Dark Knight',
            'Forrest Gump', 'Goodfellas', 'The Godfather'
        ],
        'genres': [
            'Biography|Crime|Drama', 'Action|Drama|History', 'Drama|Mystery|Thriller', 
            'Drama', 'Crime|Drama', 'Action|Sci-Fi',
            'Action|Sci-Fi|Thriller', 'Adventure|Drama|Sci-Fi', 'Action|Crime|Drama',
            'Drama|Romance', 'Biography|Crime|Drama', 'Crime|Drama'
        ],
        'popularity': [8.5, 9.2, 8.8, 9.5, 9.0, 9.3, 9.7, 9.6, 9.8, 8.9, 9.1, 9.9],
        'vote_average': [7.5, 8.2, 8.1, 8.8, 8.9, 8.7, 8.8, 8.6, 9.0, 8.8, 8.7, 9.2],
        'vote_count': [1000, 2500, 2200, 3000, 2800, 3200, 3500, 3300, 4000, 2900, 2700, 4500]
    })


@pytest.fixture
def sample_users_df():
    """
    Sample user metadata matching actual format:
    user_id,age,gender,occupation
    """
    return pd.DataFrame({
        'user_id': [119750, 125689, 130512],
        'age': [25, 35, 28],
        'gender': ['M', 'F', 'M'],
        'occupation': ['engineer', 'teacher', 'student']
    })


@pytest.fixture
def temp_db():
    """
    Creates a temporary SQLite database matching the actual schema:
    events table: timestamp, user_id, event_type, movie_id, rating, minute, raw_line, created_at
    users table: user_id, age, gender, occupation
    """
    with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
        db_path = Path(f.name)
    
    con = sqlite3.connect(str(db_path))
    cur = con.cursor()
    
    # Events table (matches real schema)
    cur.execute("""
        CREATE TABLE events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            user_id TEXT,
            event_type TEXT,
            movie_id TEXT,
            rating INTEGER,
            minute INTEGER,
            raw_line TEXT,
            created_at TEXT
        )
    """)
    
    # Sample events (matching real format)
    cur.executemany(
        "INSERT INTO events (timestamp, user_id, event_type, movie_id, rating, minute, raw_line, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ('2024-01-01T10:00:00', '119750', 'watch', 'capote+2005', None, 0, '2024-01-01T10:00:00,119750,GET /data/m/capote+2005/0.mpg', '2024-01-01 10:00:00'),
            ('2024-01-01T10:05:00', '119750', 'rating', 'capote+2005', 4, None, '2024-01-01T10:05:00,119750,GET /rate/capote+2005=4', '2024-01-01 10:05:00'),
            ('2024-01-01T10:10:00', '125689', 'watch', 'braveheart+1995', None, 2, '2024-01-01T10:10:00,125689,GET /data/m/braveheart+1995/2.mpg', '2024-01-01 10:10:00'),
        ]
    )
    
    # Users table
    cur.execute("""
        CREATE TABLE users (
            user_id TEXT PRIMARY KEY,
            age INTEGER,
            gender TEXT,
            occupation TEXT
        )
    """)
    
    cur.executemany(
        "INSERT INTO users VALUES (?, ?, ?, ?)",
        [
            ('119750', 25, 'M', 'engineer'),
            ('125689', 35, 'F', 'teacher'),
        ]
    )
    
    con.commit()
    con.close()
    
    yield db_path
    
    # Cleanup
    if db_path.exists():
        db_path.unlink()


@pytest.fixture
def sample_kafka_messages():
    """
    Sample Kafka log messages matching actual format from the stream.
    
    Real examples:
    - Watch: "2025-07-25T15:14:41,119750,GET /data/m/capote+2005/0.mpg"
    - Rating: "2025-07-25T10:05:00,119750,GET /rate/capote+2005=4"
    - Recommendation: "2024-01-01T10:10:00,456,recommendation request server1, status 200, result: movie1+2020,movie2+2021, 150ms"
    """
    return [
        "2024-01-01T10:00:00,119750,GET /data/m/capote+2005/001.mpg",
        "2024-01-01T10:05:00,119750,GET /rate/capote+2005=4",
        "2024-01-01T10:10:00,125689,recommendation request server1, status 200, result: capote+2005,braveheart+1995, 150ms",
    ]
