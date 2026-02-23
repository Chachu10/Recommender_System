from __future__ import annotations
from pathlib import Path
import pandas as pd
from dataclasses import dataclass
import numpy as np
from sklearn.decomposition import TruncatedSVD
from joblib import dump
from .config import Paths
import pickle
import logging
from typing import Dict, Any, Optional, Tuple
from datetime import datetime, timedelta
import json

LAST_DRIFT_RESULT: Optional[DriftResult] = None

@dataclass
class DriftMetrics:
    """Metrics for detecting data drift"""
    user_count: int
    movie_count: int
    event_count: int
    avg_rating: float
    rating_distribution: Dict[str, int]
    event_type_distribution: Dict[str, int]
    timestamp_range: Tuple[str, str]
    data_quality_score: float

@dataclass
class DriftResult:
    """Result of drift detection analysis"""
    has_drift: bool
    drift_score: float
    drift_details: Dict[str, Any]
    recommendation: str  # "proceed", "warning", "error"

class DataDriftDetector:
    """Detects data drift between current and baseline datasets"""
    
    def __init__(self, baseline_path: Optional[Path] = None):
        self.baseline_path = baseline_path
        self.logger = logging.getLogger(__name__)
        
    def calculate_metrics(self, events_df: pd.DataFrame) -> DriftMetrics:
        """Calculate drift detection metrics from events data"""
        
        # Basic counts
        user_count = events_df['user_id'].nunique()
        movie_count = events_df['movie_id'].nunique()
        event_count = len(events_df)
        
        # Rating statistics
        ratings = events_df[events_df['rating'].notna()]['rating']
        avg_rating = ratings.mean() if len(ratings) > 0 else 0.0
        
        # Rating distribution
        rating_dist = events_df[events_df['rating'].notna()]['rating'].value_counts().to_dict()
        rating_dist = {int(k): v for k, v in rating_dist.items()}
        
        # Event type distribution
        event_type_dist = events_df['event_type'].value_counts().to_dict()
        
        # Timestamp range
        timestamps = pd.to_datetime(events_df['timestamp'])
        timestamp_range = (timestamps.min().isoformat(), timestamps.max().isoformat())
        
        # Data quality score (0-1, higher is better)
        quality_score = self._calculate_quality_score(events_df)
        
        return DriftMetrics(
            user_count=user_count,
            movie_count=movie_count,
            event_count=event_count,
            avg_rating=avg_rating,
            rating_distribution=rating_dist,
            event_type_distribution=event_type_dist,
            timestamp_range=timestamp_range,
            data_quality_score=quality_score
        )
    
    def _calculate_quality_score(self, events_df: pd.DataFrame) -> float:
        """Calculate overall data quality score"""
        score = 1.0
        
        # Penalize missing user IDs
        missing_users = events_df['user_id'].isna().sum()
        score -= (missing_users / len(events_df)) * 0.3
        
        # Penalize missing movie IDs for watch/rating events
        watch_rating_events = events_df[events_df['event_type'].isin(['watch', 'rating'])]
        missing_movies = watch_rating_events['movie_id'].isna().sum()
        if len(watch_rating_events) > 0:
            score -= (missing_movies / len(watch_rating_events)) * 0.3
        
        # Penalize invalid ratings
        invalid_ratings = events_df[
            (events_df['rating'].notna()) & 
            ((events_df['rating'] < 1) | (events_df['rating'] > 5))
        ]
        if len(events_df[events_df['rating'].notna()]) > 0:
            score -= (len(invalid_ratings) / len(events_df[events_df['rating'].notna()])) * 0.2
        
        # Penalize duplicate events
        duplicates = events_df.duplicated(subset=['user_id', 'movie_id', 'timestamp']).sum()
        score -= (duplicates / len(events_df)) * 0.2
        
        return max(0.0, score)
    
    def detect_drift(self, current_metrics: DriftMetrics, 
                    baseline_metrics: Optional[DriftMetrics] = None) -> DriftResult:
        """Detect drift between current and baseline metrics"""
        
        if baseline_metrics is None:
            # Load baseline from file if available
            baseline_metrics = self._load_baseline_metrics()
        
        # If no baseline or baseline has no data, save current as baseline and proceed
        if baseline_metrics is None or baseline_metrics.event_count == 0:
            # No valid baseline available - save current as baseline and proceed
            self._save_baseline_metrics(current_metrics)
            return DriftResult(
                has_drift=False,
                drift_score=0.0,
                drift_details={"message": "No valid baseline available, using current data as baseline"},
                recommendation="proceed"
            )
        
        # Calculate drift scores for different metrics
        drift_details = {}
        drift_scores = []
        
        # User count drift
        user_drift = abs(current_metrics.user_count - baseline_metrics.user_count) / max(baseline_metrics.user_count, 1)
        drift_details['user_count_drift'] = user_drift
        drift_scores.append(user_drift)
        
        # Movie count drift
        movie_drift = abs(current_metrics.movie_count - baseline_metrics.movie_count) / max(baseline_metrics.movie_count, 1)
        drift_details['movie_count_drift'] = movie_drift
        drift_scores.append(movie_drift)
        
        # Event count drift
        event_drift = abs(current_metrics.event_count - baseline_metrics.event_count) / max(baseline_metrics.event_count, 1)
        drift_details['event_count_drift'] = event_drift
        drift_scores.append(event_drift)
        
        # Rating distribution drift
        rating_drift = self._calculate_distribution_drift(
            current_metrics.rating_distribution,
            baseline_metrics.rating_distribution
        )
        drift_details['rating_distribution_drift'] = rating_drift
        drift_scores.append(rating_drift)
        
        # Event type distribution drift
        event_type_drift = self._calculate_distribution_drift(
            current_metrics.event_type_distribution,
            baseline_metrics.event_type_distribution
        )
        drift_details['event_type_distribution_drift'] = event_type_drift
        drift_scores.append(event_type_drift)
        
        # Data quality drift
        quality_drift = abs(current_metrics.data_quality_score - baseline_metrics.data_quality_score)
        drift_details['quality_drift'] = quality_drift
        drift_scores.append(quality_drift)
        
        # Overall drift score (weighted average)
        overall_drift = np.mean(drift_scores)
        
        # Determine recommendation
        if overall_drift < 0.1:  # Less than 10% drift
            recommendation = "proceed"
        elif overall_drift < 0.3:  # 10-30% drift
            recommendation = "warning"
        else:  # More than 30% drift
            recommendation = "error"
        
        drift_details['overall_drift_score'] = overall_drift
        drift_details['baseline_metrics'] = baseline_metrics.__dict__
        drift_details['current_metrics'] = current_metrics.__dict__
        
        return DriftResult(
            has_drift=overall_drift > 0.1,
            drift_score=overall_drift,
            drift_details=drift_details,
            recommendation=recommendation
        )
    
    def _calculate_distribution_drift(self, current: Dict[str, int], 
                                    baseline: Dict[str, int]) -> float:
        """Calculate drift between two distributions"""
        all_keys = set(current.keys()) | set(baseline.keys())
        
        if not all_keys:
            return 0.0
        
        # Normalize distributions
        current_total = sum(current.values())
        baseline_total = sum(baseline.values())
        
        if current_total == 0 or baseline_total == 0:
            return 1.0  # Maximum drift if one is empty
        
        drift_sum = 0.0
        for key in all_keys:
            current_prob = current.get(key, 0) / current_total
            baseline_prob = baseline.get(key, 0) / baseline_total
            drift_sum += abs(current_prob - baseline_prob)
        
        return drift_sum / 2  # Normalize to 0-1 range
    
    def _load_baseline_metrics(self) -> Optional[DriftMetrics]:
        """Load baseline metrics from file"""
        if self.baseline_path and self.baseline_path.exists():
            try:
                with open(self.baseline_path, 'r') as f:
                    data = json.load(f)

                rd = data.get("rating_distribution", {})
                data["rating_distribution"] = {int(k): v for k, v in rd.items()}
                return DriftMetrics(**data)
            except Exception as e:
                self.logger.warning(f"Failed to load baseline metrics: {e}")
        return None
    
    def _save_baseline_metrics(self, metrics: DriftMetrics):
        """Save metrics as new baseline"""
        if self.baseline_path:
            self.baseline_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with open(self.baseline_path, 'w') as f:
                    json.dump(metrics.__dict__, f, indent=2)
                self.logger.info(f"Saved baseline metrics to {self.baseline_path}")
            except Exception as e:
                self.logger.error(f"Failed to save baseline metrics: {e}")

@dataclass
class MFRecommender:
    user_index: dict
    item_index: dict
    svd: TruncatedSVD
    user_factors: np.ndarray
    item_factors: np.ndarray

    def recommend(self, user_id: str, k: int = 20, exclude_items: set[str] | None = None) -> list[str]:
        exclude_items = exclude_items or set()
        if user_id not in self.user_index:
            # cold start: top items by factor norm
            scores = self.item_factors @ self.item_factors.mean(axis=0)
        else:
            uvec = self.user_factors[self.user_index[user_id]]
            scores = self.item_factors @ uvec
        # rank items
        idx_to_item = {v: k for k, v in self.item_index.items()}
        order = np.argsort(-scores)
        out = []
        for j in order:
            mid = idx_to_item[j]
            if mid not in exclude_items:
                out.append(mid)
            if len(out) >= k:
                break
        return out

def build_interaction_matrix(events: pd.DataFrame) -> tuple[np.ndarray, dict, dict]:
    users = sorted(events["user_id"].astype(str).unique().tolist())
    items = sorted(events["movie_id"].astype(str).unique().tolist())
    uix = {u:i for i,u in enumerate(users)}
    iix = {m:i for i,m in enumerate(items)}
    X = np.zeros((len(users), len(items)), dtype=np.float32)
    for _, r in events.iterrows():
        X[uix[str(r["user_id"])], iix[str(r["movie_id"])]] += 1.0
    return X, uix, iix

def train_mf(processed_dir: Path, k_latent: int = 64, random_state: int = 42) -> MFRecommender:
    events = pd.read_parquet(processed_dir / "events.parquet")
    # implicit feedback
    events = events[events["event_type"].isin(["watch","rate","like","dislike","rating"])]
    X, uix, iix = build_interaction_matrix(events)

    # SVD on interaction matrix - ensure n_components is valid
    max_components = min(X.shape) - 1
    if max_components < 1:
        raise ValueError(f"Insufficient data: matrix shape {X.shape} too small for SVD")
    n_components = min(k_latent, max_components)
    svd = TruncatedSVD(n_components=n_components, random_state=random_state)
    user_factors = svd.fit_transform(X)
    item_factors = svd.components_.T  # items x k
    return MFRecommender(uix, iix, svd, user_factors, item_factors)

LAST_DRIFT_RESULT: Optional[DriftResult] = None  # cached so retraining runner can persist drift info


def run(paths: Paths, processed_dir: Path, enable_drift_detection: bool = True, allow_drift_errors: bool = False) -> Path:
    """
    Train Matrix Factorization model with optional drift detection
    
    Args:
        paths: Configuration paths
        processed_dir: Directory containing processed data
        enable_drift_detection: Whether to perform drift detection
        allow_drift_errors: Proceed with training even if drift detector raises "error"
        
    Returns:
        Path to saved model
        
    Raises:
        RuntimeError: If drift detection fails and training should be aborted
    """
    logger = logging.getLogger(__name__)
    logger.info("Starting model training pipeline...")
    
    # Load events data
    events = pd.read_parquet(processed_dir / "events.parquet")
    logger.info(f"Loaded {len(events)} events for training")
    
    global LAST_DRIFT_RESULT
    LAST_DRIFT_RESULT = None

    # Perform drift detection if enabled
    if enable_drift_detection:
        logger.info("Performing drift detection...")
        
        # Initialize drift detector
        baseline_path = paths.models_dir / "baseline_metrics.json"
        drift_detector = DataDriftDetector(baseline_path)
        
        # Calculate current metrics
        current_metrics = drift_detector.calculate_metrics(events)
        logger.info(f"Current data quality score: {current_metrics.data_quality_score:.3f}")
        
        # Detect drift
        drift_result = drift_detector.detect_drift(current_metrics)
        LAST_DRIFT_RESULT = drift_result
        
        # Log drift results
        logger.info(f"Drift detection completed:")
        logger.info(f"  - Overall drift score: {drift_result.drift_score:.3f}")
        logger.info(f"  - Has drift: {drift_result.has_drift}")
        logger.info(f"  - Recommendation: {drift_result.recommendation}")
        
        # Handle drift results
        if drift_result.recommendation == "error":
            error_msg = f"Significant data drift detected (score: {drift_result.drift_score:.3f})."
            if allow_drift_errors:
                logger.warning(f"{error_msg} Proceeding because allow_drift_errors=True.")
                logger.warning(f"Drift details: {drift_result.drift_details}")
            else:
                error_msg = f"{error_msg} Training aborted."
                logger.error(error_msg)
                logger.error(f"Drift details: {drift_result.drift_details}")
                raise RuntimeError(error_msg)
        
        elif drift_result.recommendation == "warning":
            warning_msg = f"Moderate data drift detected (score: {drift_result.drift_score:.3f}). Proceeding with caution."
            logger.warning(warning_msg)
            logger.warning(f"Drift details: {drift_result.drift_details}")
        
        else:
            logger.info("No significant drift detected. Proceeding with training.")
    
    # Train the model
    logger.info("Training Matrix Factorization model...")
    mf = train_mf(processed_dir)
    
    # Save the model
    paths.models_dir.mkdir(parents=True, exist_ok=True)
    out_path = paths.models_dir / "matrix_factorization_model.pkl"
    with open(out_path, "wb") as f:
        pickle.dump(mf, f)
    
    logger.info(f"Model training completed successfully. Saved to {out_path}")
    return out_path

def test_drift_detection():
    """Test function to demonstrate drift detection capabilities"""
    logger = logging.getLogger(__name__)
    
    # Create sample data for testing
    sample_data = pd.DataFrame({
        'user_id': ['user1', 'user2', 'user3', 'user4', 'user5'] * 20,
        'movie_id': ['movie1', 'movie2', 'movie3', 'movie4', 'movie5'] * 20,
        'event_type': ['watch', 'rating', 'watch', 'rating', 'watch'] * 20,
        'rating': [4, 5, 3, 4, 5] * 20,
        'timestamp': pd.date_range('2024-01-01', periods=100, freq='1H')
    })
    
    # Initialize drift detector
    detector = DataDriftDetector()
    
    # Calculate metrics
    metrics = detector.calculate_metrics(sample_data)
    logger.info(f"Sample data metrics: {metrics}")
    
    # Test drift detection (no baseline, should create one)
    result = detector.detect_drift(metrics)
    logger.info(f"Drift detection result: {result}")
    
    return result
