#!/usr/bin/env python3
"""
Quick data analysis script for understanding collected data
Automatically reads the database path from config.json
"""

import os
import json
import sqlite3
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path


def load_db_path_from_config(config_path: str = "config.json") -> Path:
    """Load data directory from config.json and return the database path"""
    cfg_path = Path(config_path)

    if not cfg_path.exists():
        raise FileNotFoundError(
            f"Config file not found: {cfg_path}. "
            "Run data_collection_system.py first to generate it."
        )

    with cfg_path.open("r") as f:
        config = json.load(f)

    if "storage" not in config or "data_dir" not in config["storage"]:
        raise KeyError("Missing 'storage.data_dir' key in config.json")

    data_dir = Path(config["storage"]["data_dir"])
    db_path = data_dir / "movie_data.db"

    if not db_path.exists():
        raise FileNotFoundError(
            f"Database not found at {db_path}. "
            "Make sure data collection has been run at least once."
        )

    return db_path


def analyze_data(config_path: str = "config.json"):
    """Perform basic data analysis using the database path from config.json"""

    # Resolve DB path
    db_path = load_db_path_from_config(config_path)
    print(f"📂 Using database at: {db_path}")

    conn = sqlite3.connect(db_path)
    print("🔍 Analyzing collected data...")

    # Load data
    events_df = pd.read_sql_query("SELECT * FROM events", conn)
    movies_df = pd.read_sql_query("SELECT * FROM movies", conn)
    users_df = pd.read_sql_query("SELECT * FROM users", conn)

    print("\n Dataset Overview:")
    print(f"Events: {len(events_df):,}")
    print(f"Movies: {len(movies_df):,}")
    print(f"Users:  {len(users_df):,}")

    # --- Event analysis ---
    if len(events_df) > 0:
        print("\n Event Analysis:")
        event_counts = events_df["event_type"].value_counts()
        print(event_counts)

        # User activity
        user_activity = events_df.groupby("user_id").size()
        print("\n User Activity Distribution:")
        print(f"Mean events per user: {user_activity.mean():.1f}")
        print(f"Median events per user: {user_activity.median():.1f}")
        print(f"Most active user: {user_activity.max()} events")

        # Movie popularity
        movie_events = events_df[events_df["movie_id"].notna()]
        if len(movie_events) > 0:
            movie_popularity = movie_events.groupby("movie_id").size()
            print("\n🎬 Movie Popularity:")
            print(f"Mean events per movie: {movie_popularity.mean():.1f}")
            print(f"Most popular movie: {movie_popularity.max()} events")

            top_movies = movie_popularity.nlargest(10)
            print("\n Top 10 Movies by Activity:")
            for movie_id, count in top_movies.items():
                movie_title = "Unknown"
                if len(movies_df) > 0:
                    match = movies_df[movies_df["movie_id"] == movie_id]
                    if len(match) > 0:
                        movie_title = match.iloc[0]["title"]
                print(f"  {movie_id}: {count} events — {movie_title}")

        # Rating analysis
        ratings = events_df[events_df["event_type"] == "rating"]
        if len(ratings) > 0:
            print("\n Rating Analysis:")
            rating_dist = ratings["rating"].value_counts().sort_index()
            print("Rating distribution:")
            for rating, count in rating_dist.items():
                print(f"  {rating} stars: {count:,} ratings")
            print(f"Average rating: {ratings['rating'].mean():.2f}")

    # --- Movie metadata ---
    if len(movies_df) > 0:
        print("\n Movie Metadata Analysis:")
        print(f"Average vote average: {movies_df['vote_average'].mean():.2f}")
        print(f"Average popularity: {movies_df['popularity'].mean():.1f}")

    # --- Data quality ---
    print("\n Data Quality Assessment:")
    missing_user_ids = events_df["user_id"].isna().sum()
    missing_movie_ids = events_df[
        events_df["event_type"].isin(["watch", "rating"])
    ]["movie_id"].isna().sum()
    duplicates = events_df.duplicated().sum()
    invalid_ratings = events_df[
        (events_df["event_type"] == "rating")
        & ((events_df["rating"] < 1) | (events_df["rating"] > 5))
    ].shape[0]

    print(f"Missing user IDs: {missing_user_ids}")
    print(f"Missing movie IDs: {missing_movie_ids}")
    print(f"Duplicate events: {duplicates}")
    print(f"Invalid ratings (not 1–5): {invalid_ratings}")

    print(
        f"\n Analysis complete! Data looks "
        f"{'✅ good' if missing_user_ids < len(events_df) * 0.1 else '⚠️ concerning – many missing values'}"
    )

    conn.close()


if __name__ == "__main__":
    analyze_data()
