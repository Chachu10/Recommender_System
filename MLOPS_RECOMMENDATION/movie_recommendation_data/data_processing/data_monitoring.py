#!/usr/bin/env python3
"""
Data collection monitoring script
Shows real-time statistics about data collection progress
Automatically reads the data directory from config.json
"""

import os
import json
import time
import sqlite3
import pandas as pd
from datetime import datetime
from pathlib import Path


class DataMonitor:
    def __init__(self, config_path: str = "config.json"):
        """Initialize monitor and load DB path from config.json"""
        self.config_path = Path(config_path)
        self.config = self._load_config()
        self.data_dir = Path(self.config["storage"]["data_dir"])
        self.db_path = self.data_dir / "movie_data.db"

        if not self.db_path.exists():
            print(f"⚠️  Database not found at {self.db_path}. Run data_collection_system.py first.")
        else:
            print(f"📂 Monitoring database at: {self.db_path}")

    def _load_config(self) -> dict:
        """Load configuration file"""
        if not self.config_path.exists():
            raise FileNotFoundError(
                f"Config file not found: {self.config_path}. "
                "Run data_collection_system.py once to generate it."
            )

        with self.config_path.open("r") as f:
            config = json.load(f)

        if "storage" not in config or "data_dir" not in config["storage"]:
            raise KeyError("Missing 'storage.data_dir' in config.json")

        return config

    def get_current_stats(self):
        """Fetch current collection statistics"""
        if not self.db_path.exists():
            return None

        conn = sqlite3.connect(self.db_path)

        stats = pd.read_sql_query(
            """
            SELECT 
                (SELECT COUNT(*) FROM events) as total_events,
                (SELECT COUNT(*) FROM movies) as total_movies,
                (SELECT COUNT(*) FROM users) as total_users,
                (SELECT COUNT(DISTINCT user_id) FROM events) as unique_users_in_events,
                (SELECT COUNT(DISTINCT movie_id) FROM events WHERE movie_id IS NOT NULL) as unique_movies_in_events
            """,
            conn,
        ).iloc[0].to_dict()

        event_types = pd.read_sql_query(
            """
            SELECT event_type, COUNT(*) as count
            FROM events
            GROUP BY event_type
            """,
            conn,
        ).set_index("event_type")["count"].to_dict()

        recent_events = pd.read_sql_query(
            """
            SELECT COUNT(*) as recent_count
            FROM events
            WHERE processed_at > datetime('now', '-1 hour')
            """,
            conn,
        ).iloc[0]["recent_count"]

        conn.close()

        return {
            "basic_stats": stats,
            "event_types": event_types,
            "recent_activity": recent_events,
            "timestamp": datetime.now(),
        }

    def print_stats(self, stats):
        """Pretty print statistics"""
        if not stats:
            print(" No data found. Make sure data collection is running.")
            return

        print(f"\n📊 Data Collection Status - {stats['timestamp'].strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 60)

        basic = stats["basic_stats"]
        print(f" Total Events:   {basic['total_events']:,}")
        print(f" Unique Users:   {basic['unique_users_in_events']:,}")
        print(f" Unique Movies:  {basic['unique_movies_in_events']:,}")
        print(f" Movie Metadata: {basic['total_movies']:,}")
        print(f" User Metadata:  {basic['total_users']:,}")

        print("\n Event Types:")
        for event_type, count in stats["event_types"].items():
            print(f"  {event_type}: {count:,}")

        print(f"\n Recent Activity (last hour): {stats['recent_activity']:,} events")

        if basic["total_events"] > 0:
            movie_cov = (
                (basic["total_movies"] / basic["unique_movies_in_events"]) * 100
                if basic["unique_movies_in_events"] > 0 else 0
            )
            user_cov = (
                (basic["total_users"] / basic["unique_users_in_events"]) * 100
                if basic["unique_users_in_events"] > 0 else 0
            )
            print("\n Metadata Coverage:")
            print(f"  Movies: {movie_cov:.1f}% ({basic['total_movies']}/{basic['unique_movies_in_events']})")
            print(f"  Users:  {user_cov:.1f}% ({basic['total_users']}/{basic['unique_users_in_events']})")

    def monitor_continuous(self, interval: int = 30):
        """Continuously monitor and refresh the stats every <interval> seconds"""
        print("🔄 Starting continuous monitoring (Ctrl+C to stop)")
        try:
            while True:
                os.system("clear" if os.name == "posix" else "cls")
                stats = self.get_current_stats()
                self.print_stats(stats)
                time.sleep(interval)
        except KeyboardInterrupt:
            print("\n👋 Monitoring stopped.")


if __name__ == "__main__":
    monitor = DataMonitor("config.json")

    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--continuous":
        monitor.monitor_continuous()
    else:
        stats = monitor.get_current_stats()
        monitor.print_stats(stats)
