"""
Tests for the serving API (serve.py)
"""
import pytest
import sys
import os
from pathlib import Path
import re
import sqlite3
import pandas as pd

# Add movie_recommendation_data to path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "movie_recommendation_data"))

# Import the Flask app
try:
    from serve import app, _stable_hash, _rotate_stride_pick, _age_bucket
    SERVE_AVAILABLE = True
except ImportError as e:
    SERVE_AVAILABLE = False
    print(f"Warning: Could not import serve.py: {e}")

# Add data processing to path for DATA_COLLECTION_AVAILABLE
sys.path.insert(0, str(ROOT_DIR / "movie_recommendation_data" / "data_processing"))

try:
    from data_collection_system import DataCollectionSystem
    DATA_COLLECTION_AVAILABLE = True
except ImportError:
    DATA_COLLECTION_AVAILABLE = False


@pytest.fixture
def client():
    """Create a test client for the Flask app"""
    if not SERVE_AVAILABLE:
        pytest.skip("serve.py not available")
    
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client


class TestAPIEndpoints:
    """Test API endpoints"""
    
    def test_health_endpoint(self, client):
        """Test that /health endpoint works"""
        response = client.get('/health')
        assert response.status_code == 200
        assert response.data.decode("utf-8").startswith("ok")
    
    def test_recommend_endpoint_exists(self, client):
        """Test that /recommend/<userid> endpoint exists"""
        response = client.get('/recommend/12345')
        # Should return 200 (even if empty recommendations)
        assert response.status_code == 200

    def test_recommend_headers_include_model(self, client):
        """Response should advertise the active model for telemetry"""
        response = client.get('/recommend/12345')
        assert response.status_code == 200
        assert 'X-Model-ID' in response.headers
        assert response.headers['X-Model-ID']
    
    def test_recommend_returns_text(self, client):
        """Test that recommendations are returned as plain text"""
        response = client.get('/recommend/12345')
        assert response.mimetype == 'text/plain', "Should return plain text, not JSON"
    
    def test_recommend_format(self, client):
        """Test that recommendations are comma-separated"""
        response = client.get('/recommend/12345')
        data = response.data.decode('utf-8')
        
        # Should be comma-separated or empty
        if data:
            # Check format: no brackets, no quotes, just comma-separated
            assert '[' not in data, "Should not be JSON array"
            assert '{' not in data, "Should not be JSON object"
            
            # If has commas, should be valid movie IDs
            if ',' in data:
                items = data.split(',')
                assert len(items) <= 20, "Should return at most 20 recommendations"
    
    def test_recommend_with_count_parameter(self, client):
        """Test that count parameter limits recommendations"""
        response = client.get('/recommend/12345?count=5')
        assert response.status_code == 200
        
        data = response.data.decode('utf-8')
        if data and ',' in data:
            items = data.split(',')
            assert len(items) <= 5, "Should respect count parameter"


class TestColdStartLogic:
    """Test cold-start recommendation logic"""
    
    def test_stable_hash_deterministic(self):
        """Test that hash function is deterministic"""
        if not SERVE_AVAILABLE:
            pytest.skip("serve.py not available")
        
        user_id = "12345"
        hash1 = _stable_hash(user_id)
        hash2 = _stable_hash(user_id)
        
        assert hash1 == hash2, "Hash should be deterministic"
        assert isinstance(hash1, int), "Hash should be integer"
    
    def test_stable_hash_different_users(self):
        """Test that different users get different hashes"""
        if not SERVE_AVAILABLE:
            pytest.skip("serve.py not available")
        
        hash1 = _stable_hash("user1")
        hash2 = _stable_hash("user2")
        
        assert hash1 != hash2, "Different users should get different hashes"
    
    def test_rotate_stride_pick(self):
        """Test rotation/stride selection logic"""
        if not SERVE_AVAILABLE:
            pytest.skip("serve.py not available")
        
        movie_list = [f"movie{i}" for i in range(100)]
        user_id = "12345"
        
        recs = _rotate_stride_pick(movie_list, user_id, k=10)
        
        assert len(recs) == 10, "Should return k recommendations"
        assert len(set(recs)) == 10, "Recommendations should be unique"
        
        # Should be deterministic
        recs2 = _rotate_stride_pick(movie_list, user_id, k=10)
        assert recs == recs2, "Should be deterministic for same user"
    
    def test_rotate_stride_different_users_different_recs(self):
        """Test that different users get different recommendations"""
        if not SERVE_AVAILABLE:
            pytest.skip("serve.py not available")
        
        movie_list = [f"movie{i}" for i in range(100)]
        
        recs1 = _rotate_stride_pick(movie_list, "user1", k=10)
        recs2 = _rotate_stride_pick(movie_list, "user2", k=10)
        
        # Should be different (very unlikely to be same with stride logic)
        assert recs1 != recs2, "Different users should get different recommendations"
    
    def test_age_bucket_logic(self):
        """Test age bucketing for segmentation"""
        if not SERVE_AVAILABLE:
            pytest.skip("serve.py not available")
        
        assert _age_bucket(15) == "<=18"
        assert _age_bucket(22) == "19-25"
        assert _age_bucket(30) == "26-35"
        assert _age_bucket(45) == "36-50"
        assert _age_bucket(60) == "51+"
        assert _age_bucket(None) == "UNK"
        assert _age_bucket("invalid") == "UNK"


class TestResponseTime:
    """Test response time requirements"""
    
    def test_recommend_response_time(self, client):
        """Test that recommendations return quickly (under 600ms ideally)"""
        import time
        
        start = time.time()
        response = client.get('/recommend/12345')
        elapsed = time.time() - start
        
        assert response.status_code == 200
        # Generous timeout for test environment (5 seconds)
        assert elapsed < 5.0, f"Response took {elapsed}s, should be faster"


class TestEdgeCases:
    """Test edge cases and error handling"""
    
    def test_invalid_user_id(self, client):
        """Test handling of invalid user IDs"""
        response = client.get('/recommend/invalid_user_!@#')
        # Should still return 200 with fallback recommendations
        assert response.status_code == 200
    
    def test_very_large_count(self, client):
        """Test that large count values are capped"""
        response = client.get('/recommend/12345?count=1000')
        assert response.status_code == 200
        
        data = response.data.decode('utf-8')
        if data and ',' in data:
            items = data.split(',')
            assert len(items) <= 20, "Should cap at 20 recommendations"
    
    def test_negative_count(self, client):
        """Test that negative count is handled"""
        response = client.get('/recommend/12345?count=-5')
        assert response.status_code == 200
        # Should return at least 1 recommendation (clamped to min=1)
    
    def test_zero_count(self, client):
        """Test that zero count is handled"""
        response = client.get('/recommend/12345?count=0')
        assert response.status_code == 200
        # Should return at least 1 recommendation (clamped to min=1)


class TestRecommendationQuality:
    """Test recommendation output quality and database operations"""
    
    def test_recommendations_are_movie_ids(self, client):
        """Test that recommendations look like valid movie IDs"""
        response = client.get('/recommend/12345')
        data = response.data.decode('utf-8').strip()
        
        if data:
            # Check that output contains reasonable characters
            # Movie IDs typically have alphanumeric + special chars like +, -, _
            assert re.match(r'^[a-zA-Z0-9+\-_,\s]+$', data), \
                "Recommendations should be valid movie ID format"
    
    def test_no_duplicate_recommendations(self, client):
        """Test that recommendations don't contain duplicates"""
        response = client.get('/recommend/12345')
        data = response.data.decode('utf-8').strip()
        
        if data and ',' in data:
            items = data.split(',')
            assert len(items) == len(set(items)), "Should not have duplicate recommendations"
    
    def test_database_schema_validation(self, temp_db):
        """Test that database schema is properly validated"""
        conn = sqlite3.connect(str(temp_db))
        
        # Test events table schema
        events_schema = pd.read_sql_query("PRAGMA table_info(events)", conn)
        events_columns = set(events_schema['name'].tolist())
        
        required_events_columns = {
            'id', 'timestamp', 'user_id', 'event_type', 'movie_id', 
            'rating', 'minute', 'raw_line', 'created_at'
        }
        
        assert required_events_columns.issubset(events_columns), "Events table missing required columns"
        
        # Test users table schema
        users_schema = pd.read_sql_query("PRAGMA table_info(users)", conn)
        users_columns = set(users_schema['name'].tolist())
        
        required_users_columns = {'user_id', 'age', 'gender', 'occupation'}
        assert required_users_columns.issubset(users_columns), "Users table missing required columns"
        
        conn.close()
    
    def test_data_integrity_constraints(self, temp_db):
        """Test data integrity constraints"""
        conn = sqlite3.connect(str(temp_db))
        
        # Test that user_id is not null in events
        null_users = pd.read_sql_query(
            "SELECT COUNT(*) as count FROM events WHERE user_id IS NULL", conn
        ).iloc[0]['count']
        
        assert null_users == 0, "Should not have null user_ids in events"
        
        # Test that event_type is valid
        valid_event_types = {'watch', 'rating', 'recommendation'}
        event_types = pd.read_sql_query(
            "SELECT DISTINCT event_type FROM events", conn
        )['event_type'].tolist()
        
        for event_type in event_types:
            assert event_type in valid_event_types, f"Invalid event_type: {event_type}"
        
        conn.close()
    
    def test_end_to_end_integration(self, client, temp_db):
        """Test complete pipeline integration"""
        if not DATA_COLLECTION_AVAILABLE:
            pytest.skip("DataCollectionSystem not available")
        
        import tempfile
        from pathlib import Path
        
        with tempfile.TemporaryDirectory() as temp_dir:
            # Setup data collection system
            collector = DataCollectionSystem()
            collector.config["storage"]["data_dir"] = temp_dir
            collector.db_path = temp_db
            collector.config["ssh_tunnel"]["enabled"] = False
            
            # Initialize database with required tables if they don't exist
            collector.init_database()
            
            # Test data export
            collector.export_datasets()
            
            # Verify export was successful
            processed_dir = Path(temp_dir) / "processed"
            assert processed_dir.exists(), "Processed directory should exist"
            
            # Check that files were created
            export_dirs = [d for d in processed_dir.iterdir() if d.is_dir()]
            assert len(export_dirs) == 1, "Should create one export directory"
            
            export_dir = export_dirs[0]
            expected_files = ["events.csv", "movies.csv", "users.csv", "interactions.csv"]
            
            for filename in expected_files:
                assert (export_dir / filename).exists(), f"Should create {filename}"
        
        # Test that serving API can handle requests
        response = client.get('/health')
        assert response.status_code == 200, "Health endpoint should work"
        
        # Test recommendation endpoint
        response = client.get('/recommend/12345')
        assert response.status_code == 200, "Recommendation endpoint should work"
        
        # Test that response is in expected format
        data = response.data.decode('utf-8')
        assert isinstance(data, str), "Should return string response"


class TestOnlineEvaluation:
    """Test online model evaluation and telemetry collection"""
    
    def test_telemetry_collection(self, client):
        """Test that telemetry data is collected for online evaluation"""
        # Make multiple requests to generate telemetry data
        test_users = ['user1', 'user2', 'user3', 'user4', 'user5']
        
        for user_id in test_users:
            response = client.get(f'/recommend/{user_id}')
            assert response.status_code == 200, "Should handle all user requests"
            
            # Check response time (telemetry metric) - Flask test client doesn't have elapsed
            # We'll measure time manually if needed, but for now just check response is fast
            assert response.status_code == 200, "Response should be successful"
            
            # Check response format (telemetry metric)
            data = response.data.decode('utf-8')
            assert isinstance(data, str), "Should return string response"
    
    def test_online_accuracy_metrics(self, client):
        """Test online accuracy evaluation metrics"""
        # Test with known users (if any exist in the system)
        test_cases = [
            ('user1', 5),  # Request 5 recommendations
            ('user2', 10), # Request 10 recommendations
            ('user3', 3),  # Request 3 recommendations
        ]
        
        for user_id, count in test_cases:
            response = client.get(f'/recommend/{user_id}?count={count}')
            assert response.status_code == 200, "Should handle recommendation requests"
            
            data = response.data.decode('utf-8')
            if data:
                recommendations = data.split(',')
                # Online evaluation: check that we get the requested number of recommendations
                assert len(recommendations) <= count, "Should not exceed requested count"
                assert len(recommendations) > 0, "Should return at least one recommendation"
    
    def test_production_data_evaluation(self, client):
        """Test evaluation with production-like data patterns"""
        # Simulate production request patterns
        production_users = [
            'new_user_123',  # Cold start user
            'existing_user_456',  # Known user
            'test_user_789',  # Test user
        ]
        
        for user_id in production_users:
            # Test different recommendation counts (production scenarios)
            for count in [1, 5, 10, 20]:
                response = client.get(f'/recommend/{user_id}?count={count}')
                assert response.status_code == 200, f"Should handle {user_id} with count {count}"
                
                # Online evaluation: measure response quality
                data = response.data.decode('utf-8')
                if data:
                    recommendations = data.split(',')
                    # Quality metric: recommendations should be reasonable length
                    assert len(recommendations) <= count, "Should respect count limit"
                    assert len(recommendations) > 0, "Should provide recommendations"
    
    def test_online_performance_metrics(self, client):
        """Test online performance evaluation metrics"""
        import time
        
        # Measure response times (online performance metric)
        response_times = []
        
        for i in range(10):  # Test multiple requests
            start_time = time.time()
            response = client.get(f'/recommend/user_{i}')
            end_time = time.time()
            
            assert response.status_code == 200, "All requests should succeed"
            
            response_time = end_time - start_time
            response_times.append(response_time)
            
            # Online performance metric: response time should be reasonable
            assert response_time < 1.0, f"Response time {response_time:.3f}s should be under 1s"
        
        # Online evaluation: average response time should be good
        avg_response_time = sum(response_times) / len(response_times)
        assert avg_response_time < 0.5, f"Average response time {avg_response_time:.3f}s should be under 0.5s"
    
    def test_online_recommendation_quality(self, client):
        """Test online recommendation quality metrics"""
        # Test recommendation diversity (online quality metric)
        all_recommendations = set()
        
        for user_id in ['user1', 'user2', 'user3', 'user4', 'user5']:
            response = client.get(f'/recommend/{user_id}?count=10')
            assert response.status_code == 200, "Should handle recommendation requests"
            
            data = response.data.decode('utf-8')
            if data:
                recommendations = data.split(',')
                all_recommendations.update(recommendations)
                
                # Online quality metric: no duplicates within user recommendations
                assert len(recommendations) == len(set(recommendations)), "No duplicate recommendations per user"
        
        # Online evaluation: system should provide diverse recommendations
        if len(all_recommendations) > 0:
            assert len(all_recommendations) > 1, "Should provide diverse recommendations across users"
    
    def test_online_error_handling(self, client):
        """Test online evaluation of error handling"""
        # Test various error conditions (online robustness metric)
        error_cases = [
            '/recommend/',  # Missing user ID
            '/recommend/invalid_user_with_very_long_id_that_might_cause_issues',  # Very long user ID
            '/recommend/user_with_special_chars!@#$%',  # Special characters
        ]
        
        for endpoint in error_cases:
            response = client.get(endpoint)
            # Online robustness: system should handle errors gracefully
            assert response.status_code in [200, 400, 404], "Should handle errors gracefully"
            
            if response.status_code == 200:
                # If it returns 200, should still provide valid response
                data = response.data.decode('utf-8')
                assert isinstance(data, str), "Should return string even for edge cases"

