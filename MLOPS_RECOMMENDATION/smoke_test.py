#!/usr/bin/env python3
"""
Quick Smoke Test for Movie Recommendation Pipeline

This script performs basic smoke tests to verify the pipeline is working.
Run this first before running the comprehensive test suite.
"""

import sys
import logging
from pathlib import Path

# Add paths for imports
sys.path.append('movie_recommendation_data')
sys.path.append('movie_recommendation_data/data_processing')
sys.path.append('movie_recommendation_data/pipeline')
sys.path.append('movie_recommendation_data/models')

def test_imports():
    """Test that all critical modules can be imported"""
    print("Testing imports...")
    
    try:
        # Data collection
        from data_collection_system import DataCollectionSystem, SchemaValidator
        print("  [OK] Data collection system imported")
        
        # Models
        from matrix_factorization.model import MatrixFactorizationModel
        from hybrid.model import HybridModel
        print("  [OK] Model classes imported")
        
        # Pipeline
        from train import DataDriftDetector, DriftMetrics
        print("  [OK] Drift detection imported")
        
        # Serving
        from serve import app, get_recommendations, validate_schema
        print("  [OK] Serving API imported")
        
        return True
    except ImportError as e:
        print(f"  [FAIL] Import failed: {e}")
        return False

def test_schema_validation():
    """Test schema validation functionality"""
    print("\nTesting schema validation...")
    
    try:
        from data_collection_system import SchemaValidator
        
        # Test valid event
        valid_event = {
            'timestamp': '2024-01-01T10:00:00',
            'user_id': 'user1',
            'event_type': 'watch',
            'movie_id': 'movie1',
            'rating': None,
            'minute': 30
        }
        
        result = SchemaValidator.validate_kafka_event(valid_event)
        if result.is_valid:
            print("  [OK] Valid event validation passed")
        else:
            print(f"  [FAIL] Valid event validation failed: {result.errors}")
            return False
        
        # Test invalid event
        invalid_event = {
            'timestamp': '2024-01-01T10:00:00',
            'user_id': 'user1',
            'event_type': 'invalid_type',
            'movie_id': 'movie1',
            'rating': 6,  # Invalid rating
            'minute': -1  # Invalid minute
        }
        
        result = SchemaValidator.validate_kafka_event(invalid_event)
        if not result.is_valid:
            print("  [OK] Invalid event validation correctly failed")
        else:
            print("  [FAIL] Invalid event validation incorrectly passed")
            return False
        
        return True
    except Exception as e:
        print(f"  [FAIL] Schema validation test failed: {e}")
        return False

def test_drift_detection():
    """Test drift detection functionality"""
    print("\nTesting drift detection...")
    
    try:
        from train import DataDriftDetector
        import pandas as pd
        import numpy as np
        
        # Create sample data
        sample_data = pd.DataFrame({
            'user_id': ['user1', 'user2', 'user3'] * 10,
            'movie_id': ['movie1', 'movie2', 'movie3'] * 10,
            'event_type': ['watch', 'rating', 'watch'] * 10,
            'rating': [4, 5, 3] * 10,
            'timestamp': pd.date_range('2024-01-01', periods=30, freq='1h')
        })
        
        # Test drift detector
        detector = DataDriftDetector()
        metrics = detector.calculate_metrics(sample_data)
        
        # Verify basic metrics
        if metrics.user_count == 3 and metrics.movie_count == 3 and metrics.event_count == 30:
            print("  [OK] Drift metrics calculation passed")
        else:
            print(f"  [FAIL] Drift metrics calculation failed: users={metrics.user_count}, movies={metrics.movie_count}, events={metrics.event_count}")
            return False
        
        # Test drift detection
        result = detector.detect_drift(metrics)
        if result.recommendation == 'proceed':
            print("  [OK] Drift detection passed")
        else:
            print(f"  [FAIL] Drift detection failed: {result.recommendation}")
            return False
        
        return True
    except Exception as e:
        print(f"  [FAIL] Drift detection test failed: {e}")
        return False

def test_model_creation():
    """Test model creation and basic functionality"""
    print("\nTesting model creation...")
    
    try:
        from matrix_factorization.model import MatrixFactorizationModel
        import pandas as pd
        
        # Create sample data
        sample_data = pd.DataFrame({
            'user_id': ['user1', 'user2', 'user3'] * 5,
            'movie_id': ['movie1', 'movie2', 'movie3'] * 5,
            'rating': [4, 5, 3] * 5
        })
        
        # Test model creation
        model = MatrixFactorizationModel(n_components=2)
        model.fit(sample_data)
        
        # Test recommendation
        recommendations = model.recommend('user1', k=3)
        if len(recommendations) > 0:
            print("  [OK] Model creation and recommendation passed")
        else:
            print("  [FAIL] Model recommendation failed")
            return False
        
        return True
    except Exception as e:
        print(f"  [FAIL] Model creation test failed: {e}")
        return False

def test_serving_api():
    """Test serving API functionality"""
    print("\nTesting serving API...")
    
    try:
        from serve import get_recommendations, validate_schema
        
        # Test schema validation
        valid_request = {'user_id': 'user1', 'count': 5}
        result = validate_schema(valid_request, 'recommendation_request')
        print("  [OK] API schema validation passed")
        
        # Test recommendation function
        recommendations = get_recommendations('user1', count=3)
        if isinstance(recommendations, list) and len(recommendations) > 0:
            print("  [OK] API recommendation function passed")
        else:
            print("  [FAIL] API recommendation function failed")
            return False
        
        return True
    except Exception as e:
        print(f"  [FAIL] Serving API test failed: {e}")
        return False

def main():
    """Run all smoke tests"""
    print("=" * 50)
    print("MOVIE RECOMMENDATION PIPELINE SMOKE TEST")
    print("=" * 50)
    
    tests = [
        ("Imports", test_imports),
        ("Schema Validation", test_schema_validation),
        ("Drift Detection", test_drift_detection),
        ("Model Creation", test_model_creation),
        ("Serving API", test_serving_api)
    ]
    
    passed = 0
    total = len(tests)
    
    for test_name, test_func in tests:
        try:
            if test_func():
                passed += 1
            else:
                print(f"[FAIL] {test_name} test failed")
        except Exception as e:
            print(f"[FAIL] {test_name} test crashed: {e}")
    
    print("\n" + "=" * 50)
    print(f"SMOKE TEST SUMMARY: {passed}/{total} tests passed")
    print("=" * 50)
    
    if passed == total:
        print("All smoke tests passed! Pipeline is ready.")
        return 0
    else:
        print("Some tests failed. Check the errors above.")
        return 1

if __name__ == "__main__":
    exit(main())