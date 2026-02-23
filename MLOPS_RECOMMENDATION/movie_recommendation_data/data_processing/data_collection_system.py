# Corrected Data Collection System
# File: data_collection_system.py

import os
import json
import time
import logging
import requests
import pandas as pd
import threading
from datetime import datetime, timedelta
from kafka import KafkaConsumer
from typing import Dict, List, Optional, Any
import re
import sqlite3
from pathlib import Path
import subprocess
from dataclasses import dataclass
from enum import Enum
import argparse


class EventType(Enum):
    """Valid event types"""
    WATCH = "watch"
    RATING = "rating"
    RECOMMENDATION = "recommendation"


@dataclass
class ValidationResult:
    """Result of schema validation"""
    is_valid: bool
    errors: List[str]
    warnings: List[str]


class SchemaValidator:
    """Schema validation for data collection system"""
    
    # Define schemas for different data types
    SCHEMAS = {
        'kafka_event': {
            'required_fields': ['timestamp', 'user_id', 'event_type'],
            'optional_fields': ['movie_id', 'rating', 'minute'],
            'field_types': {
                'timestamp': str,
                'user_id': str,
                'event_type': str,
                'movie_id': (str, type(None)),
                'rating': (int, type(None)),
                'minute': (int, type(None))
            },
            'field_constraints': {
                'event_type': {'allowed_values': ['watch', 'rating', 'recommendation']},
                'rating': {'min': 1, 'max': 5},
                'minute': {'min': 0}
            }
        },
        'movie_api_response': {
            'required_fields': ['movie_id'],
            'optional_fields': ['title', 'genres', 'release_date', 'vote_average', 'vote_count', 'popularity'],
            'field_types': {
                'movie_id': str,
                'title': (str, type(None)),
                'genres': (str, list, type(None)),
                'release_date': (str, type(None)),
                'vote_average': (int, float, type(None)),
                'vote_count': (int, type(None)),
                'popularity': (int, float, type(None))
            },
            'field_constraints': {
                'vote_average': {'min': 0, 'max': 10},
                'vote_count': {'min': 0},
                'popularity': {'min': 0}
            }
        },
        'user_api_response': {
            'required_fields': ['user_id'],
            'optional_fields': ['age', 'gender', 'occupation', 'zip_code'],
            'field_types': {
                'user_id': str,
                'age': (int, type(None)),
                'gender': (str, type(None)),
                'occupation': (str, type(None)),
                'zip_code': (str, type(None))
            },
            'field_constraints': {
                'age': {'min': 1, 'max': 120},
                'gender': {'allowed_values': ['M', 'F', 'Other', 'Unknown', None]}
            }
        }
    }
    
    @classmethod
    def _numeric_like(cls, s: str) -> bool:
        s = s.strip()
        if s == "": 
            return False
        try:
            float(s)
            return True
        except Exception:
            return False

    @classmethod
    def _normalize_inplace(cls, data: Dict[str, Any], schema: Dict[str, Any]) -> None:
        """
        Normalize values *before* type checks:
        - "" -> None
        - numeric-like strings -> int/float
        - genres: split string to list
        """
        # Treat empty strings as None everywhere
        for k, v in list(data.items()):
            if isinstance(v, str) and v.strip() == "":
                data[k] = None

        # Coerce known numeric fields for this schema
        numeric_fields = []
        if schema is cls.SCHEMAS.get('movie_api_response'):
            numeric_fields = ['vote_average', 'vote_count', 'popularity']
        elif schema is cls.SCHEMAS.get('kafka_event'):
            numeric_fields = ['rating', 'minute']
        elif schema is cls.SCHEMAS.get('user_api_response'):
            numeric_fields = ['age']

        for k in numeric_fields:
            if k in data and data[k] is not None:
                v = data[k]
                if isinstance(v, str) and cls._numeric_like(v):
                    # int if it looks like int; else float
                    data[k] = int(v) if v.strip().isdigit() or v.strip().lstrip("-").isdigit() else float(v)

        # Normalize genres (string -> list) for movie schema
        if schema is cls.SCHEMAS.get('movie_api_response'):
            g = data.get('genres', None)
            if isinstance(g, str):
                # common delimiters: ',' or '|'
                parts = [p.strip() for p in re.split(r'[|,]', g) if p.strip()]
                data['genres'] = parts

        if schema is cls.SCHEMAS.get('user_api_response'):
            if 'user_id' in data and data['user_id'] is not None:
                # API may return int; store as str consistently
                if isinstance(data['user_id'], (int, float)):
                    # floats slip in sometimes—coerce via int then str if they're whole numbers
                    try:
                        iv = int(data['user_id'])
                        data['user_id'] = str(iv)
                    except Exception:
                        data['user_id'] = str(data['user_id'])
                elif not isinstance(data['user_id'], str):
                    data['user_id'] = str(data['user_id'])

            # zip_code sometimes arrives as int; store as str to preserve leading zeros
            if 'zip_code' in data and data['zip_code'] is not None and not isinstance(data['zip_code'], str):
                data['zip_code'] = str(data['zip_code'])

        elif schema is cls.SCHEMAS.get('kafka_event'):
            if 'user_id' in data and data['user_id'] is not None and not isinstance(data['user_id'], str):
                data['user_id'] = str(data['user_id'])

    @classmethod
    def validate(cls, data: Dict[str, Any], schema_name: str) -> ValidationResult:
        """
        Validate data against a defined schema.
        NOTE: We normalize values *before* type checks to prevent false type errors.
        """
        if schema_name not in cls.SCHEMAS:
            return ValidationResult(False, [f"Unknown schema: {schema_name}"], [])

        schema = cls.SCHEMAS[schema_name]
        # Work on a shallow copy so we don't mutate caller's dict unexpectedly
        data = dict(data)

        errors: List[str] = []
        warnings: List[str] = []

        # ---- 1) Required fields ----
        for field in schema.get('required_fields', []):
            if field not in data:
                errors.append(f"Missing required field: {field}")

        # ---- 2) Normalize BEFORE type checks ----
        try:
            cls._normalize_inplace(data, schema)
        except Exception as e:
            errors.append(f"Normalization error: {e}")

        # ---- 3) Field type checks ----
        field_types = schema.get('field_types', {})
        for field, expected_type in field_types.items():
            if field in data:
                value = data[field]
                # allow None when listed as type(None) or in a tuple containing it
                allow_none = (expected_type is type(None)) or (isinstance(expected_type, tuple) and type(None) in expected_type)
                if value is None and allow_none:
                    pass
                elif value is None and not allow_none:
                    errors.append(f"Field '{field}' must be {expected_type}, got NoneType")
                else:
                    if isinstance(expected_type, tuple):
                        if not isinstance(value, expected_type):
                            errors.append(f"Field '{field}' must be one of {expected_type}, got {type(value)} (value={value!r})")
                    else:
                        if not isinstance(value, expected_type):
                            errors.append(f"Field '{field}' must be {expected_type}, got {type(value)} (value={value!r})")

        # ---- 4) Constraints (min/max/allowed_values) ----
        field_constraints = schema.get('field_constraints', {})
        for field, constraints in field_constraints.items():
            if field in data and data[field] is not None:
                value = data[field]
                # Min/Max
                if 'min' in constraints and isinstance(value, (int, float)) and value < constraints['min']:
                    errors.append(f"Field '{field}' must be >= {constraints['min']}, got {value}")
                if 'max' in constraints and isinstance(value, (int, float)) and value > constraints['max']:
                    errors.append(f"Field '{field}' must be <= {constraints['max']}, got {value}")
                # Allowed values
                if 'allowed_values' in constraints and value not in constraints['allowed_values']:
                    errors.append(f"Field '{field}' must be one of {constraints['allowed_values']}, got {value}")

        return ValidationResult(is_valid=len(errors) == 0, errors=errors, warnings=warnings)
    
    @classmethod
    def validate_kafka_event(cls, event: Dict[str, Any]) -> ValidationResult:
        """Validate Kafka event data"""
        return cls.validate(event, 'kafka_event')
    
    @classmethod
    def validate_movie_data(cls, movie_data: Dict[str, Any]) -> ValidationResult:
        """Validate movie API response data"""
        return cls.validate(movie_data, 'movie_api_response')
    
    @classmethod
    def validate_user_data(cls, user_data: Dict[str, Any]) -> ValidationResult:
        """Validate user API response data"""
        return cls.validate(user_data, 'user_api_response')

class DataCollectionSystem:
    """
    Complete data collection system for movie recommendation project
    Handles Kafka streams, API data, storage, and monitoring
    """
    
    def __init__(self, config_file: str = "config.json"):
        self.config = self.load_config(config_file)
        self.setup_logging()
        self.setup_storage()
        self.kafka_consumer = None
        self.collection_active = False
        self.ssh_tunnel_process = None

        # Short-hands derived from new config schema
        self.api_base = self.config["apis"]["base_url"].rstrip("/")
        self.api_user = self.config["apis"]["username"]
        self.api_pass = self.config["apis"]["password"]
        self.api_timeout = self.config["apis"]["timeout"]
        self.api_delay = self.config["apis"]["rate_limit_delay"]
        self.movie_ep = self.config["apis"]["movie_endpoint"]
        self.user_ep  = self.config["apis"]["user_endpoint"]
        self.kafka_bootstrap = self.config["kafka"]["bootstrap_local"]
        
    def load_config(self, config_file: str) -> Dict:
        """Load configuration from file or create template (new schema with single 'apis' block)."""
        template_config = {
            "kafka": {
                "bootstrap_local": "localhost:9092",
                "topic": "movielog16",
                "consumer_timeout_ms": 8000,
                "auto_offset_reset": "latest",
                "enable_auto_commit": False
            },
            "apis": {
                "base_url": "http://128.2.220.241:8080",
                "username": "tunnel",
                "password": "mlip-kafka",
                "timeout": 15,
                "rate_limit_delay": 0.2
            },
            "ssh_tunnel": {
                "enabled": True,
                "ssh_user": "tunnel",
                "ssh_host": "128.2.220.241",
                "ssh_key_path": str(Path.home() / ".ssh/id_rsa"),
                "local_port": 9092,
                "remote_port": 9092,
                "strict_host_key_checking": "accept-new"
            },
            "storage": {
                "data_dir": "./data/collected",
                "backup_enabled": True
            },
            "collection": {
                "batch_size": 1000,
                "max_retries": 3,
                "retry_delay": 5
            }
        }

        if os.path.exists(config_file):
            with open(config_file, 'r') as f:
                cfg = json.load(f)
        else:
            with open(config_file, 'w') as f:
                json.dump(template_config, f, indent=2)
            print(f"Created template config file: {config_file}")
            print("Please update it with actual values before running!")
            cfg = template_config

        # ---- Minimal validation / defaults ----
        if "kafka" not in cfg or "topic" not in cfg["kafka"]:
            raise KeyError("config['kafka']['topic'] is required")
        cfg["kafka"].setdefault("bootstrap_local", "localhost:9092")
        cfg["kafka"].setdefault("consumer_timeout_ms", 8000)
        cfg["kafka"].setdefault("auto_offset_reset", "earliest")
        cfg["kafka"].setdefault("enable_auto_commit", False)

        if "apis" not in cfg or "base_url" not in cfg["apis"]:
            raise KeyError("config['apis']['base_url'] is required")
        cfg["apis"].setdefault("username", "tunnel")
        cfg["apis"].setdefault("password", "mlip-kafka")
        cfg["apis"].setdefault("timeout", 15)
        cfg["apis"].setdefault("rate_limit_delay", 0.2)

        if "ssh_tunnel" not in cfg:
            cfg["ssh_tunnel"] = template_config["ssh_tunnel"]
        cfg["ssh_tunnel"].setdefault("enabled", True)
        cfg["ssh_tunnel"].setdefault("ssh_user", "tunnel")
        cfg["ssh_tunnel"].setdefault("ssh_host", "128.2.220.241")
        cfg["ssh_tunnel"].setdefault("ssh_key_path", str(Path.home() / ".ssh/id_rsa"))
        cfg["ssh_tunnel"].setdefault("local_port", 9092)
        cfg["ssh_tunnel"].setdefault("remote_port", 9092)
        cfg["ssh_tunnel"].setdefault("strict_host_key_checking", "accept-new")

        if "storage" not in cfg:
            cfg["storage"] = template_config["storage"]
        if "collection" not in cfg:
            cfg["collection"] = template_config["collection"]

        # Fixed endpoints (since config now consolidates APIs)
        cfg["apis"]["movie_endpoint"] = "/movie"
        cfg["apis"]["user_endpoint"]  = "/user"

        return cfg
    
    def setup_logging(self):
        """Setup comprehensive logging"""
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('data_collection.log'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)
    
    def setup_storage(self):
        """Setup storage directories and database"""
        data_dir = Path(self.config['storage']['data_dir'])
        data_dir.mkdir(parents=True, exist_ok=True)
        
        # Create subdirectories
        (data_dir / 'kafka').mkdir(exist_ok=True)
        (data_dir / 'movies').mkdir(exist_ok=True)
        (data_dir / 'users').mkdir(exist_ok=True)
        (data_dir / 'processed').mkdir(exist_ok=True)
        (data_dir / 'backups').mkdir(exist_ok=True)
        
        # Setup SQLite database for structured storage
        self.db_path = data_dir / 'movie_data.db'
        self.init_database()
    
    def init_database(self):
        """Initialize SQLite database with required tables"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Events table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                user_id TEXT,
                event_type TEXT,
                movie_id TEXT,
                rating INTEGER,
                minute INTEGER,
                raw_data TEXT,
                processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Movies table - movie_id is TEXT (string like "ToyStory1995")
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
        
        # Users table - user_id is TEXT but contains numbers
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
        
        # Data collection stats
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS collection_stats (
                date TEXT PRIMARY KEY,
                events_collected INTEGER,
                movies_fetched INTEGER,
                users_fetched INTEGER,
                errors_count INTEGER
            )
        ''')
        
        conn.commit()
        conn.close()
        self.logger.info("Database initialized successfully")

    def create_ssh_tunnel(self):
        """Create SSH tunnel for Kafka access (9092 only, per config)."""
        ssh_cfg = self.config.get('ssh_tunnel', {})
        if not ssh_cfg.get('enabled', False):
            return True
            
        ssh_user = ssh_cfg.get("ssh_user", "tunnel")
        ssh_host = ssh_cfg["ssh_host"]
        key_path = ssh_cfg.get("ssh_key_path", str(Path.home() / ".ssh/id_rsa"))
        local_port = str(ssh_cfg.get("local_port", 9092))
        remote_port = str(ssh_cfg.get("remote_port", 9092))
        strict = ssh_cfg.get("strict_host_key_checking", "accept-new")

        tunnel_command = [
            'ssh',
            '-i', key_path,
            '-o', f'StrictHostKeyChecking={strict}',
            f'{ssh_user}@{ssh_host}',
            '-L', f'{local_port}:localhost:{remote_port}',
            '-NT'
        ]
        
        try:
            print("Creating SSH tunnel...")
            self.ssh_tunnel_process = subprocess.Popen(
                tunnel_command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            
            # Wait for tunnel to establish
            time.sleep(3)
            
            if self.ssh_tunnel_process.poll() is None:
                print("SSH tunnel established successfully")
                return True
            else:
                out, err = self.ssh_tunnel_process.communicate()
                print(f"SSH tunnel failed to establish: {err.decode()}")
                return False
                
        except Exception as e:
            print(f"Error creating SSH tunnel: {e}")
            return False

    def test_connectivity(self) -> Dict[str, bool]:
        """Test connectivity to Kafka and Movie/User APIs (new config schema)."""
        results = {}
        
        # Create SSH tunnel first (Kafka)
        tunnel_success = self.create_ssh_tunnel()
        if not tunnel_success:
            return {'kafka': False, 'movie_api': False, 'user_api': False}
        
        # Test Kafka through tunnel
        try:
            consumer = KafkaConsumer(
                self.config['kafka']['topic'],
                bootstrap_servers=[self.kafka_bootstrap],
                value_deserializer=lambda m: m.decode('utf-8'),
                consumer_timeout_ms=self.config['kafka']['consumer_timeout_ms'],
                auto_offset_reset=self.config['kafka']['auto_offset_reset'],
                enable_auto_commit=self.config['kafka']['enable_auto_commit'],
                security_protocol="PLAINTEXT",
            )
            consumer.close()
            results['kafka'] = True
            self.logger.info("Kafka connectivity: SUCCESS")
        except Exception as e:
            results['kafka'] = False
            self.logger.error(f"Kafka connectivity: FAILED - {e}")
        
        # Test Movie API - using a sample string movie ID, fallback numeric
        try:
            sample_movie_id = "inception+2010"
            response = requests.get(
                f"{self.api_base}{self.movie_ep}/{sample_movie_id}",
                auth=(self.api_user, self.api_pass),
                timeout=self.api_timeout
            )
            if response.status_code != 200:
                response = requests.get(
                    f"{self.api_base}{self.movie_ep}/1",
                    auth=(self.api_user, self.api_pass),
                    timeout=self.api_timeout
                )
            results['movie_api'] = response.status_code == 200
            self.logger.info(f"Movie API connectivity: {'SUCCESS' if results['movie_api'] else f'HTTP {response.status_code}'}")
        except Exception as e:
            results['movie_api'] = False
            self.logger.error(f"Movie API connectivity: FAILED - {e}")
        
        # Test User API - using numeric user ID
        try:
            response = requests.get(
                f"{self.api_base}{self.user_ep}/1",
                auth=(self.api_user, self.api_pass),
                timeout=self.api_timeout
            )
            results['user_api'] = response.status_code == 200
            self.logger.info(f"User API connectivity: {'SUCCESS' if results['user_api'] else f'HTTP {response.status_code}'}")
        except Exception as e:
            results['user_api'] = False
            self.logger.error(f"User API connectivity: FAILED - {e}")
        
        return results

    def parse_kafka_event(self, event_line: str) -> Optional[Dict[str, Any]]:
        """Parse a single Kafka event line - handles string movie IDs properly with schema validation"""
        try:
            parts = event_line.strip().split(',', 2)
            if len(parts) < 3:
                self.logger.warning(f"Malformed event line (insufficient parts): {event_line}")
                return None
            
            timestamp = parts[0]
            user_id = parts[1]  # User ID is numeric but stored as string
            action = parts[2]
            
            event = {
                'timestamp': timestamp,
                'user_id': user_id,
                'raw_data': event_line,
                'event_type': 'unknown',
                'movie_id': None,
                'rating': None,
                'minute': None
            }
            
            # Parse recommendation request
            if 'recommendation request' in action:
                event['event_type'] = 'recommendation'
                
            # Parse movie watching - movie_id is a STRING
            elif '/data/m/' in action:
                event['event_type'] = 'watch'
                # Extract movie ID as string, not converting to int
                match = re.search(r'/data/m/([^/]+)/(\d+)\.mpg', action)
                if match:
                    event['movie_id'] = match.group(1)  # Keep as string
                    event['minute'] = int(match.group(2))
                    
            # Parse rating - movie_id is a STRING
            elif '/rate/' in action:
                event['event_type'] = 'rating'
                # Extract movie ID as string and rating as int
                match = re.search(r'/rate/([^=]+)=(\d+)', action)
                if match:
                    event['movie_id'] = match.group(1)  # Keep as string
                    event['rating'] = int(match.group(2))
            
            # Validate the parsed event against schema
            validation_result = SchemaValidator.validate_kafka_event(event)
            
            if not validation_result.is_valid:
                self.logger.error(f"Schema validation failed for event: {event_line}")
                self.logger.error(f"Validation errors: {validation_result.errors}")
                # Log warnings if any
                if validation_result.warnings:
                    self.logger.warning(f"Validation warnings: {validation_result.warnings}")
                return None
            
            # Log warnings if any
            if validation_result.warnings:
                self.logger.warning(f"Schema validation warnings for event: {validation_result.warnings}")
            
            self.logger.debug(f"Successfully parsed and validated event: {event['event_type']} for user {user_id}")
            return event
            
        except Exception as e:
            self.logger.error(f"Error parsing event: {event_line} - {e}")
            return None

    def collect_kafka_stream(self, duration_hours: float = 1.0):
        """Collect Kafka stream data for specified duration in hours."""
        duration_hours = max(duration_hours, 0.0)
        duration_seconds = duration_hours * 3600
        self.logger.info(f"Starting Kafka collection for {duration_hours} hours")
        
        try:
            consumer = KafkaConsumer(
                self.config['kafka']['topic'],
                bootstrap_servers=[self.kafka_bootstrap],
                value_deserializer=lambda m: m.decode('utf-8'),
                auto_offset_reset=self.config['kafka']['auto_offset_reset'],
                consumer_timeout_ms=self.config['kafka']['consumer_timeout_ms'],
                enable_auto_commit=self.config['kafka']['enable_auto_commit'],
            )
            
            events = []
            start_time = time.time()
            event_count = 0
            
            for message in consumer:
                parsed_event = self.parse_kafka_event(message.value)
                if parsed_event:
                    events.append(parsed_event)
                    event_count += 1
                    
                    # Save in batches
                    if event_count % self.config['collection']['batch_size'] == 0:
                        self.save_events_batch(events)
                        events = []
                        self.logger.info(f"Processed {event_count} events")
                
                # Check duration
                if duration_seconds > 0 and time.time() - start_time > duration_seconds:
                    break
            
            # Save remaining events
            if events:
                self.save_events_batch(events)
            
            consumer.close()
            self.logger.info(f"Kafka collection completed. Total events: {event_count}")
            return event_count
            
        except Exception as e:
            self.logger.error(f"Error in Kafka collection: {e}")
            return 0

    def save_events_batch(self, events: List[Dict]):
        """Save a batch of events to database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        for event in events:
            cursor.execute('''
                INSERT INTO events (timestamp, user_id, event_type, movie_id, rating, minute, raw_data)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                event['timestamp'],
                event['user_id'],
                event['event_type'],
                event['movie_id'],  # This is now properly a string
                event['rating'],
                event['minute'],
                event['raw_data']
            ))
        
        conn.commit()
        conn.close()

    def fetch_movie_data(self, movie_id: str) -> Optional[Dict]:
        """Fetch data for a specific movie - movie_id is a STRING with schema validation"""
        for attempt in range(self.config['collection']['max_retries']):
            try:
                url = f"{self.api_base}{self.movie_ep}/{movie_id}"
                response = requests.get(
                    url,
                    auth=(self.api_user, self.api_pass),
                    timeout=self.api_timeout
                )
                
                if response.status_code == 200:
                    movie_data = response.json()
                    
                    # Add movie_id to the response if not present
                    if 'movie_id' not in movie_data:
                        movie_data['movie_id'] = movie_id
                    
                    # Validate the movie data against schema
                    validation_result = SchemaValidator.validate_movie_data(movie_data)
                    
                    if not validation_result.is_valid:
                        self.logger.error(f"Schema validation failed for movie {movie_id}: {validation_result.errors}")
                        # Log warnings if any
                        if validation_result.warnings:
                            self.logger.warning(f"Validation warnings: {validation_result.warnings}")
                        return None
                    
                    # Log warnings if any
                    if validation_result.warnings:
                        self.logger.warning(f"Schema validation warnings for movie {movie_id}: {validation_result.warnings}")
                    
                    self.logger.debug(f"Successfully fetched and validated movie data for {movie_id}")
                    return movie_data
                    
                elif response.status_code == 429:  # Rate limited
                    self.logger.warning(f"Rate limited for movie {movie_id}, waiting...")
                    time.sleep(self.config['collection']['retry_delay'] * 2)
                else:
                    self.logger.warning(f"Movie {movie_id} returned status {response.status_code}")
                    return None
                    
            except Exception as e:
                self.logger.error(f"Error fetching movie {movie_id}, attempt {attempt + 1}: {e}")
                if attempt < self.config['collection']['max_retries'] - 1:
                    time.sleep(self.config['collection']['retry_delay'])
        
        return None

    def fetch_user_data(self, user_id: str) -> Optional[Dict]:
        """Fetch data for a specific user - user_id should be numeric with schema validation"""
        for attempt in range(self.config['collection']['max_retries']):
            try:
                url = f"{self.api_base}{self.user_ep}/{user_id}"
                response = requests.get(
                    url,
                    auth=(self.api_user, self.api_pass),
                    timeout=self.api_timeout
                )
                
                if response.status_code == 200:
                    user_data = response.json()
                    
                    # Add user_id to the response if not present
                    if 'user_id' not in user_data:
                        user_data['user_id'] = user_id
                    
                    # Validate the user data against schema
                    validation_result = SchemaValidator.validate_user_data(user_data)
                    
                    if not validation_result.is_valid:
                        self.logger.error(f"Schema validation failed for user {user_id}: {validation_result.errors}")
                        # Log warnings if any
                        if validation_result.warnings:
                            self.logger.warning(f"Validation warnings: {validation_result.warnings}")
                        return None
                    
                    # Log warnings if any
                    if validation_result.warnings:
                        self.logger.warning(f"Schema validation warnings for user {user_id}: {validation_result.warnings}")
                    
                    self.logger.debug(f"Successfully fetched and validated user data for {user_id}")
                    return user_data
                    
                elif response.status_code == 429:  # Rate limited
                    self.logger.warning(f"Rate limited for user {user_id}, waiting...")
                    time.sleep(self.config['collection']['retry_delay'] * 2)
                else:
                    self.logger.warning(f"User {user_id} returned status {response.status_code}")
                    return None
                    
            except Exception as e:
                self.logger.error(f"Error fetching user {user_id}, attempt {attempt + 1}: {e}")
                if attempt < self.config['collection']['max_retries'] - 1:
                    time.sleep(self.config['collection']['retry_delay'])
        
        return None

    def batch_collect_metadata(self):
        """Collect metadata for movies and users found in events"""
        conn = sqlite3.connect(self.db_path)
        
        # Get unique movie IDs from events (these are strings)
        movie_ids = pd.read_sql_query('''
            SELECT DISTINCT movie_id FROM events 
            WHERE movie_id IS NOT NULL 
            AND movie_id NOT IN (SELECT movie_id FROM movies)
            LIMIT 1000
        ''', conn)['movie_id'].tolist()
        
        # Get unique user IDs from events (these are numeric but stored as strings)
        user_ids = pd.read_sql_query('''
            SELECT DISTINCT user_id FROM events 
            WHERE user_id NOT IN (SELECT user_id FROM users)
            LIMIT 1000
        ''', conn)['user_id'].tolist()
        
        self.logger.info(f"Collecting metadata for {len(movie_ids)} movies and {len(user_ids)} users")
        
        # Collect movie metadata
        movies_collected = 0
        for movie_id in movie_ids:
            movie_data = self.fetch_movie_data(movie_id)  # movie_id is string
            if movie_data:
                self.save_movie_data(movie_id, movie_data)
                movies_collected += 1
                if movies_collected % 50 == 0:
                    self.logger.info(f"Collected {movies_collected} movies")
            
            time.sleep(self.api_delay)
        
        # Collect user metadata
        users_collected = 0
        for user_id in user_ids:
            user_data = self.fetch_user_data(user_id)  # user_id is numeric string
            if user_data:
                self.save_user_data(user_id, user_data)
                users_collected += 1
                if users_collected % 50 == 0:
                    self.logger.info(f"Collected {users_collected} users")
            
            time.sleep(self.api_delay)
        
        conn.close()
        self.logger.info(f"Metadata collection completed: {movies_collected} movies, {users_collected} users")

    def get_schema_validation_stats(self) -> Dict[str, Any]:
        """Get schema validation statistics from the database"""
        conn = sqlite3.connect(self.db_path)
        
        try:
            # Get total events count
            total_events = pd.read_sql_query("SELECT COUNT(*) as count FROM events", conn).iloc[0]['count']
            
            # Get events by type
            events_by_type = pd.read_sql_query("""
                SELECT event_type, COUNT(*) as count 
                FROM events 
                GROUP BY event_type
            """, conn)
            
            # Get validation issues (events with missing critical fields)
            missing_user_ids = pd.read_sql_query("""
                SELECT COUNT(*) as count 
                FROM events 
                WHERE user_id IS NULL OR user_id = ''
            """, conn).iloc[0]['count']
            
            missing_movie_ids = pd.read_sql_query("""
                SELECT COUNT(*) as count 
                FROM events 
                WHERE event_type IN ('watch', 'rating') 
                AND (movie_id IS NULL OR movie_id = '')
            """, conn).iloc[0]['count']
            
            # Get invalid ratings
            invalid_ratings = pd.read_sql_query("""
                SELECT COUNT(*) as count 
                FROM events 
                WHERE event_type = 'rating' 
                AND (rating < 1 OR rating > 5)
            """, conn).iloc[0]['count']
            
            # Get movies and users counts
            total_movies = pd.read_sql_query("SELECT COUNT(*) as count FROM movies", conn).iloc[0]['count']
            total_users = pd.read_sql_query("SELECT COUNT(*) as count FROM users", conn).iloc[0]['count']
            
            stats = {
                'total_events': total_events,
                'events_by_type': events_by_type.to_dict('records'),
                'validation_issues': {
                    'missing_user_ids': missing_user_ids,
                    'missing_movie_ids': missing_movie_ids,
                    'invalid_ratings': invalid_ratings
                },
                'data_quality_score': self._calculate_data_quality_score(
                    total_events, missing_user_ids, missing_movie_ids, invalid_ratings
                ),
                'total_movies': total_movies,
                'total_users': total_users
            }
            
            return stats
            
        except Exception as e:
            self.logger.error(f"Error getting validation stats: {e}")
            return {}
        finally:
            conn.close()
    
    def _calculate_data_quality_score(self, total_events: int, missing_user_ids: int, 
                                     missing_movie_ids: int, invalid_ratings: int) -> float:
        """Calculate data quality score based on validation issues"""
        if total_events == 0:
            return 100.0
        
        total_issues = missing_user_ids + missing_movie_ids + invalid_ratings
        quality_score = max(0.0, 100.0 - (total_issues / total_events) * 100.0)
        return round(quality_score, 2)

    def save_movie_data(self, movie_id: str, movie_data: Dict):
        """Save movie data to database - movie_id is string"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT OR REPLACE INTO movies 
            (movie_id, title, genres, release_date, vote_average, vote_count, popularity, overview, imdb_id, tmdb_id, raw_data)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            movie_id,  # Keep as string
            movie_data.get('title', ''),
            json.dumps(movie_data.get('genres', [])),
            movie_data.get('release_date', ''),
            movie_data.get('vote_average', 0),
            movie_data.get('vote_count', 0),
            movie_data.get('popularity', 0),
            movie_data.get('overview', ''),
            movie_data.get('imdb_id', ''),
            movie_data.get('tmdb_id', ''),
            json.dumps(movie_data)
        ))
        
        conn.commit()
        conn.close()

    def save_user_data(self, user_id: str, user_data: Dict):
        """Save user data to database - user_id is numeric string"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT OR REPLACE INTO users 
            (user_id, age, gender, occupation, zip_code, raw_data)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            user_id,  # Keep as string even though it's numeric
            user_data.get('age', 0),
            user_data.get('gender', ''),
            user_data.get('occupation', ''),
            user_data.get('zip_code', ''),
            json.dumps(user_data)
        ))
        
        conn.commit()
        conn.close()

    def export_datasets(self):
        """Export datasets in multiple formats for model training"""
        conn = sqlite3.connect(self.db_path)
        data_dir = Path(self.config['storage']['data_dir']) / 'processed'
        
        # Create the processed directory if it doesn't exist
        data_dir.mkdir(parents=True, exist_ok=True)
        
        # Create timestamped subdirectory
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        export_dir = data_dir / timestamp
        export_dir.mkdir(exist_ok=True)
        
        # Export events
        events_df = pd.read_sql_query('SELECT * FROM events', conn)
        events_df.to_csv(export_dir / 'events.csv', index=False)
        events_df.to_parquet(export_dir / 'events.parquet', index=False)
        
        # Export movies
        movies_df = pd.read_sql_query('SELECT * FROM movies', conn)
        movies_df.to_csv(export_dir / 'movies.csv', index=False)
        movies_df.to_parquet(export_dir / 'movies.parquet', index=False)
        
        # Export users
        users_df = pd.read_sql_query('SELECT * FROM users', conn)
        users_df.to_csv(export_dir / 'users.csv', index=False)
        users_df.to_parquet(export_dir / 'users.parquet', index=False)
        
        # Create training-ready datasets
        # User-movie interaction matrix
        interactions = pd.read_sql_query('''
            SELECT user_id, movie_id, 
                   CASE WHEN event_type = 'rating' THEN rating 
                        WHEN event_type = 'watch' THEN 1 
                        ELSE 0 END as score,
                   event_type, timestamp
            FROM events 
            WHERE movie_id IS NOT NULL
        ''', conn)
        interactions.to_csv(export_dir / 'interactions.csv', index=False)
        
        # Ratings only
        ratings = pd.read_sql_query('''
            SELECT user_id, movie_id, rating, timestamp
            FROM events 
            WHERE event_type = 'rating' AND rating IS NOT NULL
        ''', conn)
        ratings.to_csv(export_dir / 'ratings.csv', index=False)
        
        conn.close()
        self.logger.info(f"Datasets exported successfully to {export_dir}")

    def __del__(self):
        """Cleanup SSH tunnel when object is destroyed"""
        if hasattr(self, 'ssh_tunnel_process') and self.ssh_tunnel_process:
            try:
                self.ssh_tunnel_process.terminate()
                self.ssh_tunnel_process.wait(timeout=5)
            except:
                self.ssh_tunnel_process.kill()


# Usage example
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the movie data collection bootstrapper.")
    parser.add_argument(
        "--config",
        default="config.json",
        help="Path to config.json (defaults to repo root config.json).",
    )
    parser.add_argument(
        "--duration-hours",
        type=float,
        default=0.05,
        help="Kafka streaming duration in hours (default 0.05 ≈ 3 minutes).",
    )
    args = parser.parse_args()

    collector = DataCollectionSystem(config_file=args.config)
    
    print("=== Movie Recommendation Data Collection System ===")
    print("1. Testing connectivity...")
    
    # Test all connections
    connectivity = collector.test_connectivity()
    
    if not all(connectivity.values()):
        print("Some connections failed. Please check your config.json file.")
        for service, status in connectivity.items():
            print(f"  {service}: {'SUCCESS' if status else 'FAILED'}")
        exit(1)
    
    print("All connections successful!")
    
    # Start initial data collection
    print("\n2. Starting initial data collection...")
    
    # Collect Kafka data
    duration = max(args.duration_hours, 0.0)
    if duration == 0:
        print("Skipping Kafka collection because duration-hours was set to 0.")
    else:
        collector.collect_kafka_stream(duration_hours=duration)
    
    # Collect metadata for discovered movies/users
    collector.batch_collect_metadata()
    
    # Export datasets
    collector.export_datasets()
    
    print("Initial data collection complete!")
