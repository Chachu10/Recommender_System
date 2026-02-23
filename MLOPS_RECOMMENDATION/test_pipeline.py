#!/usr/bin/env python3
"""
Comprehensive Pipeline Testing Script

This script tests the entire movie recommendation pipeline:
1. Data Collection System
2. Data Processing and Export
3. Model Training with Drift Detection
4. Serving API
5. End-to-End Integration

Usage:
    python test_pipeline.py [--component COMPONENT] [--verbose]
"""

import sys
import os
import time
import logging
import tempfile
import subprocess
import requests
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import pandas as pd
import numpy as np
from dataclasses import dataclass
import argparse

# Add paths for imports
sys.path.append('movie_recommendation_data')
sys.path.append('movie_recommendation_data/data_processing')
sys.path.append('movie_recommendation_data/pipeline')
sys.path.append('movie_recommendation_data/models')

@dataclass
class TestResult:
    """Result of a pipeline test"""
    component: str
    test_name: str
    passed: bool
    message: str
    duration: float
    details: Optional[Dict] = None

class PipelineTester:
    """Comprehensive pipeline testing suite"""
    
    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.results: List[TestResult] = []
        self.temp_dir = Path(tempfile.mkdtemp())
        self.logger = self._setup_logging()
        
    def _setup_logging(self) -> logging.Logger:
        """Setup logging configuration"""
        level = logging.DEBUG if self.verbose else logging.INFO
        logging.basicConfig(
            level=level,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        return logging.getLogger(__name__)
    
    def run_test(self, component: str, test_name: str, test_func) -> TestResult:
        """Run a single test and record results"""
        self.logger.info(f"Running {component}.{test_name}...")
        
        start_time = time.time()
        try:
            result = test_func()
            duration = time.time() - start_time
            
            if isinstance(result, bool):
                passed = result
                message = "PASSED" if result else "FAILED"
                details = None
            elif isinstance(result, dict):
                passed = result.get('passed', False)
                message = result.get('message', 'Unknown result')
                details = result.get('details')
            else:
                passed = True
                message = "PASSED"
                details = None
            
            test_result = TestResult(
                component=component,
                test_name=test_name,
                passed=passed,
                message=message,
                duration=duration,
                details=details
            )
            
            self.results.append(test_result)
            
            if passed:
                self.logger.info(f"✅ {component}.{test_name} PASSED ({duration:.2f}s)")
            else:
                self.logger.error(f"❌ {component}.{test_name} FAILED: {message}")
            
            return test_result
            
        except Exception as e:
            duration = time.time() - start_time
            test_result = TestResult(
                component=component,
                test_name=test_name,
                passed=False,
                message=f"Exception: {str(e)}",
                duration=duration
            )
            self.results.append(test_result)
            self.logger.error(f"❌ {component}.{test_name} FAILED: {str(e)}")
            return test_result
    
    def test_data_collection_system(self):
        """Test the data collection system"""
        self.logger.info("Testing Data Collection System...")
        
        # Test 1: Import and initialization
        def test_import():
            try:
                from data_collection_system import DataCollectionSystem, SchemaValidator
                return True
            except ImportError as e:
                return {'passed': False, 'message': f'Import failed: {e}'}
        
        # Test 2: Schema validation
        def test_schema_validation():
            try:
                from data_collection_system import SchemaValidator
                
                # Test valid Kafka event
                valid_event = {
                    'timestamp': '2024-01-01T10:00:00',
                    'user_id': 'user1',
                    'event_type': 'watch',
                    'movie_id': 'movie1',
                    'rating': None,
                    'minute': 30
                }
                
                result = SchemaValidator.validate_kafka_event(valid_event)
                if not result.is_valid:
                    return {'passed': False, 'message': f'Valid event failed validation: {result.errors}'}
                
                # Test invalid Kafka event
                invalid_event = {
                    'timestamp': '2024-01-01T10:00:00',
                    'user_id': 'user1',
                    'event_type': 'invalid_type',
                    'movie_id': 'movie1',
                    'rating': 6,  # Invalid rating
                    'minute': -1  # Invalid minute
                }
                
                result = SchemaValidator.validate_kafka_event(invalid_event)
                if result.is_valid:
                    return {'passed': False, 'message': 'Invalid event passed validation'}
                
                return True
            except Exception as e:
                return {'passed': False, 'message': f'Schema validation failed: {e}'}
        
        # Test 3: Data collection system initialization
        def test_system_init():
            try:
                from data_collection_system import DataCollectionSystem
                
                # Create test config
                test_config = {
                    'kafka': {'topic': 'test_topic'},
                    'apis': {
                        'movie_api': {'base_url': 'http://test.com'},
                        'user_api': {'base_url': 'http://test.com'}
                    },
                    'storage': {'data_dir': str(self.temp_dir)},
                    'collection': {'batch_size': 100}
                }
                
                system = DataCollectionSystem(test_config)
                return True
            except Exception as e:
                return {'passed': False, 'message': f'System initialization failed: {e}'}
        
        # Run tests
        self.run_test("DataCollection", "import", test_import)
        self.run_test("DataCollection", "schema_validation", test_schema_validation)
        self.run_test("DataCollection", "system_init", test_system_init)
    
    def test_drift_detection(self):
        """Test drift detection functionality"""
        self.logger.info("Testing Drift Detection...")
        
        def test_drift_detector():
            try:
                from train import DataDriftDetector, DriftMetrics
                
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
                
                # Verify metrics
                if metrics.user_count != 3:
                    return {'passed': False, 'message': f'Expected 3 users, got {metrics.user_count}'}
                
                if metrics.movie_count != 3:
                    return {'passed': False, 'message': f'Expected 3 movies, got {metrics.movie_count}'}
                
                if metrics.event_count != 30:
                    return {'passed': False, 'message': f'Expected 30 events, got {metrics.event_count}'}
                
                # Test drift detection (no baseline)
                result = detector.detect_drift(metrics)
                if result.recommendation != 'proceed':
                    return {'passed': False, 'message': f'Expected proceed, got {result.recommendation}'}
                
                return True
            except Exception as e:
                return {'passed': False, 'message': f'Drift detection failed: {e}'}
        
        self.run_test("DriftDetection", "drift_detector", test_drift_detector)
    
    def test_model_training(self):
        """Test model training pipeline"""
        self.logger.info("Testing Model Training...")
        
        def test_model_imports():
            try:
                from matrix_factorization.model import MatrixFactorizationModel
                from hybrid.model import HybridModel
                return True
            except ImportError as e:
                return {'passed': False, 'message': f'Model import failed: {e}'}
        
        def test_model_creation():
            try:
                from matrix_factorization.model import MatrixFactorizationModel
                
                # Create sample data
                sample_data = pd.DataFrame({
                    'user_id': ['user1', 'user2', 'user3'] * 5,
                    'movie_id': ['movie1', 'movie2', 'movie3'] * 5,
                    'rating': [4, 5, 3] * 5
                })
                
                # Test model creation and training
                model = MatrixFactorizationModel(n_components=2)
                model.fit(sample_data)
                
                # Test prediction
                recommendations = model.recommend('user1', k=5)
                if len(recommendations) == 0:
                    return {'passed': False, 'message': 'No recommendations generated'}
                
                return True
            except Exception as e:
                return {'passed': False, 'message': f'Model training failed: {e}'}
        
        self.run_test("ModelTraining", "model_imports", test_model_imports)
        self.run_test("ModelTraining", "model_creation", test_model_creation)
    
    def test_serving_api(self):
        """Test the serving API"""
        self.logger.info("Testing Serving API...")
        
        def test_api_import():
            try:
                from serve import app, get_recommendations, validate_schema
                return True
            except ImportError as e:
                return {'passed': False, 'message': f'API import failed: {e}'}
        
        def test_schema_validation():
            try:
                from serve import validate_schema
                
                # Test valid request
                valid_request = {'user_id': 'user1', 'count': 10}
                result = validate_schema(valid_request, 'recommendation_request')
                
                # Test invalid request
                invalid_request = {'user_id': 'user1', 'count': 100}  # Too many
                try:
                    validate_schema(invalid_request, 'recommendation_request')
                    return {'passed': False, 'message': 'Invalid request passed validation'}
                except ValueError:
                    pass  # Expected
                
                return True
            except Exception as e:
                return {'passed': False, 'message': f'Schema validation failed: {e}'}
        
        def test_recommendation_function():
            try:
                from serve import get_recommendations
                
                # Test recommendation generation
                recommendations = get_recommendations('user1', count=5)
                
                if not isinstance(recommendations, list):
                    return {'passed': False, 'message': 'Recommendations not a list'}
                
                if len(recommendations) == 0:
                    return {'passed': False, 'message': 'No recommendations generated'}
                
                return True
            except Exception as e:
                return {'passed': False, 'message': f'Recommendation function failed: {e}'}
        
        self.run_test("ServingAPI", "api_import", test_api_import)
        self.run_test("ServingAPI", "schema_validation", test_schema_validation)
        self.run_test("ServingAPI", "recommendation_function", test_recommendation_function)
    
    def test_end_to_end(self):
        """Test end-to-end pipeline integration"""
        self.logger.info("Testing End-to-End Integration...")
        
        def test_pipeline_flow():
            try:
                # This is a simplified end-to-end test
                # In a real scenario, you'd test the full pipeline flow
                
                # Test 1: Data collection
                from data_collection_system import DataCollectionSystem
                
                # Test 2: Model training
                from matrix_factorization.model import MatrixFactorizationModel
                
                # Test 3: Serving
                from serve import get_recommendations
                
                # Test 4: Drift detection
                from train import DataDriftDetector
                
                return True
            except Exception as e:
                return {'passed': False, 'message': f'End-to-end test failed: {e}'}
        
        self.run_test("EndToEnd", "pipeline_flow", test_pipeline_flow)
    
    def run_all_tests(self, components: Optional[List[str]] = None):
        """Run all tests or specific components"""
        if components is None:
            components = ['data_collection', 'drift_detection', 'model_training', 'serving_api', 'end_to_end']
        
        self.logger.info(f"Starting pipeline tests for components: {components}")
        
        if 'data_collection' in components:
            self.test_data_collection_system()
        
        if 'drift_detection' in components:
            self.test_drift_detection()
        
        if 'model_training' in components:
            self.test_model_training()
        
        if 'serving_api' in components:
            self.test_serving_api()
        
        if 'end_to_end' in components:
            self.test_end_to_end()
        
        self.print_summary()
    
    def print_summary(self):
        """Print test summary"""
        total_tests = len(self.results)
        passed_tests = sum(1 for r in self.results if r.passed)
        failed_tests = total_tests - passed_tests
        
        print(f"\n{'='*60}")
        print(f"PIPELINE TEST SUMMARY")
        print(f"{'='*60}")
        print(f"Total Tests: {total_tests}")
        print(f"Passed: {passed_tests}")
        print(f"Failed: {failed_tests}")
        print(f"Success Rate: {(passed_tests/total_tests)*100:.1f}%")
        
        if failed_tests > 0:
            print(f"\nFAILED TESTS:")
            for result in self.results:
                if not result.passed:
                    print(f"  ❌ {result.component}.{result.test_name}: {result.message}")
        
        print(f"\nDETAILED RESULTS:")
        for result in self.results:
            status = "✅ PASS" if result.passed else "❌ FAIL"
            print(f"  {status} {result.component}.{result.test_name} ({result.duration:.2f}s)")
            if result.details and self.verbose:
                print(f"    Details: {result.details}")
        
        print(f"{'='*60}")
        
        # Cleanup
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

def main():
    """Main function"""
    parser = argparse.ArgumentParser(description='Test the movie recommendation pipeline')
    parser.add_argument('--component', nargs='+', 
                       choices=['data_collection', 'drift_detection', 'model_training', 'serving_api', 'end_to_end'],
                       help='Specific components to test')
    parser.add_argument('--verbose', '-v', action='store_true', help='Verbose output')
    
    args = parser.parse_args()
    
    tester = PipelineTester(verbose=args.verbose)
    tester.run_all_tests(args.component)

if __name__ == "__main__":
    main()
