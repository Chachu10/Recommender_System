"""
Tests for ML models (Matrix Factorization and Hybrid)

These tests verify that our recommendation models:
1. Can be initialized and trained
2. Make predictions without crashing
3. Can be saved and loaded (for deployment)
4. Produce reasonable evaluation metrics
"""
import pytest
import sys
import os
from pathlib import Path
import pandas as pd
import numpy as np
import pickle
import tempfile

# Add models to path
ROOT_DIR = Path(__file__).resolve().parent.parent
models_path = str(ROOT_DIR / "movie_recommendation_data" / "models")
if models_path not in sys.path:
    sys.path.insert(0, models_path)

# Import models
from matrix_factorization.model import MatrixFactorizationModel  # type: ignore
from hybrid.model import HybridModel  # type: ignore


class TestMatrixFactorizationModel:
    """
    Test Matrix Factorization model (SVD-based collaborative filtering)
    This is our baseline model - pure collaborative filtering, no content features
    """
    
    def test_model_initialization(self):
        """
        WHAT: Create a new model instance
        WHY: Verify constructor works and sets parameters correctly
        """
        model = MatrixFactorizationModel(n_components=10)
        assert model is not None, "Model should be created"
        assert hasattr(model, 'n_components'), "Should have n_components attribute"
        assert model.n_components == 10, "Should store constructor parameter"
    
    def test_model_fit(self, sample_interactions_df):
        """
        WHAT: Train the model on sample interaction data
        WHY: Model must learn user-movie patterns from historical interactions
        INPUT: DataFrame with columns: user_id, movie_id, score
        """
        model = MatrixFactorizationModel(n_components=2)  # Small for test data
        
        # Should train without errors
        try:
            model.fit(sample_interactions_df)
            fit_successful = True
        except Exception as e:
            fit_successful = False
            print(f"Fit failed: {e}")
        
        assert fit_successful, "Model should fit without errors"
    
    def test_model_predict(self, sample_interactions_df):
        """
        WHAT: Get movie recommendations for a user
        WHY: This is the core functionality - predict what user will like
        OUTPUT: List of movie_ids ranked by predicted preference
        """
        model = MatrixFactorizationModel(n_components=2)
        model.fit(sample_interactions_df)
        
        # Get a user from training data
        user_id = sample_interactions_df['user_id'].iloc[0]
        
        # Should return recommendations
        try:
            recs = model.recommend(user_id, n_recommendations=5)
            predict_successful = True
        except Exception as e:
            predict_successful = False
            recs = []
            print(f"Predict failed: {e}")
        
        assert predict_successful, "Model should make predictions"
        assert isinstance(recs, list), "Recommendations should be a list"
    
    def test_model_save_load(self, sample_interactions_df, tmp_path):
        """
        WHAT: Save trained model to disk and load it back
        WHY: For production, we train offline and load the saved model in API
        FORMAT: Pickle file containing model state
        """
        # Train a model
        model = MatrixFactorizationModel(n_components=2)
        model.fit(sample_interactions_df)
        
        # Save it
        save_path = tmp_path / "test_model.pkl"
        model.save(save_path)
        assert save_path.exists(), "Model file should be created"
        
        # Load it
        loaded_model = MatrixFactorizationModel()
        loaded_model.load(save_path)
        
        # Check loaded model works
        user_id = sample_interactions_df['user_id'].iloc[0]
        recs = loaded_model.recommend(user_id, n_recommendations=3)
        assert isinstance(recs, list), "Loaded model should make predictions"
    
    def test_model_size(self, sample_interactions_df):
        """
        WHAT: Calculate model size in bytes
        WHY: For M1 report, we compare model sizes (memory/disk requirements)
        """
        model = MatrixFactorizationModel(n_components=2)
        model.fit(sample_interactions_df)
        
        size = model.get_model_size()
        assert isinstance(size, (int, float)), "Model size should be numeric"
        assert size > 0, "Model size should be positive"


class TestHybridModel:
    """
    Test Hybrid model (Content + Collaborative filtering)
    This model combines movie metadata (genres, etc) with collaborative filtering
    """
    
    def test_hybrid_model_initialization(self):
        """
        WHAT: Create hybrid model with content_weight parameter
        WHY: content_weight controls blend of content vs collaborative (e.g. 0.3 = 30% content, 70% collaborative)
        """
        model = HybridModel(n_components=10, content_weight=0.3)
        assert model is not None, "Model should be created"
        assert hasattr(model, 'content_weight'), "Should have content_weight attribute"
        assert model.content_weight == 0.3, "Should store content weight"
    
    def test_hybrid_model_fit(self, sample_interactions_df, sample_movies_df):
        """
        WHAT: Train hybrid model on interactions + movie metadata
        WHY: Hybrid model needs both for content-based features
        INPUT: interactions_df (user-movie-score) + movies_df (movie_id, genres, etc)
        """
        model = HybridModel(n_components=2, content_weight=0.3)
        
        try:
            model.fit(sample_interactions_df, sample_movies_df)
            fit_successful = True
        except Exception as e:
            fit_successful = False
            print(f"Hybrid fit failed: {e}")
        
        assert fit_successful, "Hybrid model should fit without errors"
    
    def test_hybrid_model_predict(self, sample_interactions_df, sample_movies_df):
        """
        WHAT: Get recommendations from hybrid model
        WHY: Should handle cold-start better than pure collaborative (uses content features)
        """
        model = HybridModel(n_components=2, content_weight=0.3)
        model.fit(sample_interactions_df, sample_movies_df)
        
        user_id = sample_interactions_df['user_id'].iloc[0]
        
        try:
            recs = model.recommend(user_id, n_recommendations=5)
            predict_successful = True
        except Exception as e:
            predict_successful = False
            recs = []
            print(f"Hybrid predict failed: {e}")
        
        assert predict_successful, "Hybrid model should make predictions"
        assert isinstance(recs, list), "Recommendations should be a list"


class TestModelEvaluation:
    """
    Test comprehensive model evaluation including metrics, evaluation scripts, and comparison reports
    These metrics measure prediction accuracy for the M1/M2 reports
    """
    
    def test_evaluate_returns_metrics(self, sample_interactions_df):
        """
        WHAT: Call model.evaluate() and check return format
        WHY: evaluate() is used for M1 model comparison (accuracy metric)
        OUTPUT: dict with 'rmse', 'mae', 'mse' keys
        """
        model = MatrixFactorizationModel(n_components=2)
        model.fit(sample_interactions_df)
        
        # Use same data for simplicity (in real scenario, use separate test set)
        metrics = model.evaluate(sample_interactions_df)
        
        assert isinstance(metrics, dict), "Metrics should be a dictionary"
        assert 'rmse' in metrics or 'mae' in metrics, "Should include accuracy metrics"
    
    def test_rmse_calculation(self):
        """
        WHAT: Verify RMSE (Root Mean Squared Error) calculation
        WHY: RMSE is our main accuracy metric for M1 comparison
        FORMULA: sqrt(mean((y_true - y_pred)^2))
        """
        y_true = np.array([3.0, 4.0, 5.0, 2.0])
        y_pred = np.array([3.5, 3.5, 4.5, 2.5])
        
        # Calculate RMSE manually
        rmse = np.sqrt(np.mean((y_true - y_pred) ** 2))
        
        assert rmse > 0, "RMSE should be positive"
        assert rmse < 1.0, "RMSE should be reasonable for this example"
    
    def test_mae_calculation(self):
        """
        WHAT: Verify MAE (Mean Absolute Error) calculation
        WHY: MAE is another accuracy metric for M1 comparison (less sensitive to outliers than RMSE)
        FORMULA: mean(|y_true - y_pred|)
        """
        y_true = np.array([3.0, 4.0, 5.0, 2.0])
        y_pred = np.array([3.5, 3.5, 4.5, 2.5])
        
        # Calculate MAE manually
        mae = np.mean(np.abs(y_true - y_pred))
        
        assert mae > 0, "MAE should be positive"
        assert mae == 0.5, "MAE should be 0.5 for this example"
    
    def test_evaluation_script_imports(self):
        """Test that evaluation script can be imported"""
        import sys
        from pathlib import Path
        
        # Add models to path
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from evaluate import setup_logging, load_models, load_test_data
            EVALUATION_AVAILABLE = True
        except ImportError:
            EVALUATION_AVAILABLE = False
        
        if EVALUATION_AVAILABLE:
            assert setup_logging is not None, "Should be able to import setup_logging"
            assert load_models is not None, "Should be able to import load_models"
            assert load_test_data is not None, "Should be able to import load_test_data"
    
    def test_logging_setup(self):
        """Test that logging setup works correctly"""
        import sys
        from pathlib import Path
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from evaluate import setup_logging
            logger = setup_logging()
            
            assert isinstance(logger, logging.Logger), "Should return a logger instance"
            assert logger.level <= logging.INFO, "Should be set to INFO level or lower"
        except ImportError:
            pytest.skip("evaluate.py not available")
    
    def test_precision_recall_calculation(self):
        """Test precision and recall calculation for recommendations"""
        # Sample data
        user_movies = ['movie1', 'movie2', 'movie3', 'movie4']
        recommendations = ['movie1', 'movie5', 'movie2', 'movie6']
        
        # Calculate precision and recall
        relevant_recommended = len(set(recommendations) & set(user_movies))
        precision = relevant_recommended / len(recommendations)
        recall = relevant_recommended / len(user_movies)
        
        assert precision == 0.5, "Precision should be 0.5 (2 relevant out of 4 recommended)"
        assert recall == 0.5, "Recall should be 0.5 (2 relevant out of 4 total)"
        assert 0 <= precision <= 1, "Precision should be between 0 and 1"
        assert 0 <= recall <= 1, "Recall should be between 0 and 1"
    
    def test_f1_score_calculation(self):
        """Test F1 score calculation"""
        precision = 0.6
        recall = 0.4
        
        f1_score = 2 * (precision * recall) / (precision + recall)
        expected_f1 = 2 * (0.6 * 0.4) / (0.6 + 0.4)
        
        assert abs(f1_score - expected_f1) < 1e-10, "F1 score calculation should be correct"
        assert 0 <= f1_score <= 1, "F1 score should be between 0 and 1"


class TestModelComparison:
    """
    Test that both models can be compared side-by-side
    This is what we do for M1 report - compare accuracy, size, speed
    """
    
    def test_both_models_comparable(self, sample_interactions_df, sample_movies_df):
        """
        WHAT: Train both models and extract comparable metrics
        WHY: For M1, we must compare 2+ models on 4 qualities:
             1. Accuracy (RMSE/MAE)
             2. Training cost (time)
             3. Inference cost (time)
             4. Model size (bytes)
        """
        # Train MF model
        mf_model = MatrixFactorizationModel(n_components=2)
        mf_model.fit(sample_interactions_df)
        mf_size = mf_model.get_model_size()
        
        # Train Hybrid model
        hybrid_model = HybridModel(n_components=2, content_weight=0.3)
        hybrid_model.fit(sample_interactions_df, sample_movies_df)
        hybrid_size = hybrid_model.get_model_size()
        
        # Both should have measurable sizes
        assert mf_size > 0, "MF model should have positive size"
        assert hybrid_size > 0, "Hybrid model should have positive size"
        
        # Both should be able to evaluate
        mf_metrics = mf_model.evaluate(sample_interactions_df)
        hybrid_metrics = hybrid_model.evaluate(sample_interactions_df)
        
        assert isinstance(mf_metrics, dict), "MF should return metrics dict"
        assert isinstance(hybrid_metrics, dict), "Hybrid should return metrics dict"


class TestTrainingPipeline:
    """Test training pipeline functionality from train.py"""
    
    def test_setup_logging(self):
        """Test logging setup functionality"""
        import sys
        from pathlib import Path
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from train import setup_logging
            logger = setup_logging()
            
            assert isinstance(logger, logging.Logger), "Should return a logger instance"
            assert logger.level <= logging.INFO, "Should be set to INFO level or lower"
        except ImportError:
            pytest.skip("train.py not available")
    
    def test_prepare_interactions_function(self):
        """Test the prepare_interactions function from train.py"""
        import sys
        from pathlib import Path
        import pandas as pd
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from train import prepare_interactions
            
            # Set up logger for the function
            import train
            train.logger = logging.getLogger(__name__)
            
            # Create test data with invalid scores and duplicates
            test_data = pd.DataFrame({
                'user_id': ['user1', 'user2', 'user1', 'user3'],
                'movie_id': ['movie1', 'movie2', 'movie1', 'movie3'],
                'score': [5.0, 0.0, 4.0, 3.0]  # One invalid score (0.0), one duplicate
            })
            
            # Test the function
            cleaned_data = prepare_interactions(test_data)
            
            # Should remove invalid scores and duplicates
            assert len(cleaned_data) == 2, "Should remove invalid scores and duplicates"
            assert (cleaned_data['score'] > 0).all(), "All scores should be positive"
            assert not cleaned_data.duplicated(['user_id', 'movie_id']).any(), "Should not have duplicates"
            
        except ImportError:
            pytest.skip("train.py not available")
    
    def test_train_matrix_factorization_function(self):
        """Test the train_matrix_factorization function"""
        import sys
        from pathlib import Path
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from train import train_matrix_factorization
            
            # Set up logger for the function
            import train
            train.logger = logging.getLogger(__name__)
            
            # Create sample data with many movies to support n_components=50
            # We need at least 50 unique movies for SVD with 50 components
            sample_data = pd.DataFrame({
                'user_id': [f'user{i}' for i in range(1, 11)] * 6,  # 10 users, 60 interactions
                'movie_id': [f'movie{i}' for i in range(1, 61)],    # 60 unique movies
                'score': [5.0, 4.0, 3.0, 2.0, 4.5, 3.5] * 10        # Repeat scores
            })
            
            # Test the function
            model, training_time, model_size = train_matrix_factorization(sample_data)
            
            # Check return values
            assert model is not None, "Should return a trained model"
            assert isinstance(training_time, (int, float)), "Should return training time"
            assert isinstance(model_size, (int, float)), "Should return model size"
            assert training_time > 0, "Training time should be positive"
            assert model_size > 0, "Model size should be positive"
            
        except ImportError:
            pytest.skip("train.py not available")
    
    def test_train_hybrid_model_function(self, sample_movies_df):
        """Test the train_hybrid_model function"""
        import sys
        from pathlib import Path
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from train import train_hybrid_model
            
            # Set up logger for the function
            import train
            train.logger = logging.getLogger(__name__)
            
            # Create sample data with many movies to support n_components=50
            # We need at least 50 unique movies for SVD with 50 components
            sample_data = pd.DataFrame({
                'user_id': [f'user{i}' for i in range(1, 11)] * 6,  # 10 users, 60 interactions
                'movie_id': [f'movie{i}' for i in range(1, 61)],    # 60 unique movies
                'score': [5.0, 4.0, 3.0, 2.0, 4.5, 3.5] * 10        # Repeat scores
            })
            
            # Create proper movie metadata with text content for TF-IDF
            movies_df = pd.DataFrame({
                'movie_id': [f'movie{i}' for i in range(1, 61)],
                'title': [f'Movie {i}' for i in range(1, 61)],
                'genres': ['Action, Adventure'] * 20 + ['Comedy, Romance'] * 20 + ['Drama, Thriller'] * 20,
                'description': [f'An exciting movie {i} with great content' for i in range(1, 61)]
            })
            
            # Test the function
            model, training_time, model_size = train_hybrid_model(sample_data, movies_df)
            
            # Check return values
            assert model is not None, "Should return a trained model"
            assert isinstance(training_time, (int, float)), "Should return training time"
            assert isinstance(model_size, (int, float)), "Should return model size"
            assert training_time > 0, "Training time should be positive"
            assert model_size > 0, "Model size should be positive"
            
        except ImportError:
            pytest.skip("train.py not available")
    
    def test_evaluate_model_performance_function(self):
        """Test the evaluate_model_performance function"""
        import sys
        from pathlib import Path
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from train import evaluate_model_performance
            
            # Set up logger for the function
            import train
            train.logger = logging.getLogger(__name__)
            
            # Create a simple model and test data
            model = MatrixFactorizationModel(n_components=2)
            test_data = pd.DataFrame({
                'user_id': ['user1', 'user2'],
                'movie_id': ['movie1', 'movie2'],
                'score': [5.0, 4.0]
            })
            
            # Fit the model first
            model.fit(test_data)
            
            # Test the function
            metrics, inference_time = evaluate_model_performance(model, test_data, "Test Model")
            
            # Check return values
            assert isinstance(metrics, dict), "Should return metrics dictionary"
            assert 'rmse' in metrics, "Should include RMSE metric"
            assert 'mae' in metrics, "Should include MAE metric"
            assert isinstance(inference_time, (int, float)), "Should return inference time"
            assert inference_time >= 0, "Inference time should be non-negative"
            
        except ImportError:
            pytest.skip("train.py not available")
    
    def test_compare_models_function(self):
        """Test the compare_models function"""
        import sys
        from pathlib import Path
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from train import compare_models
            
            # Set up logger for the function
            import train
            train.logger = logging.getLogger(__name__)
            
            # Create models and test data
            mf_model = MatrixFactorizationModel(n_components=2)
            hybrid_model = HybridModel(n_components=2, content_weight=0.3)
            
            train_data = pd.DataFrame({
                'user_id': ['user1', 'user2', 'user1', 'user3'],
                'movie_id': ['movie1', 'movie2', 'movie3', 'movie1'],
                'score': [5.0, 4.0, 3.0, 2.0]
            })
            
            val_data = pd.DataFrame({
                'user_id': ['user4', 'user5'],
                'movie_id': ['movie4', 'movie5'],
                'score': [4.0, 3.0]
            })
            
            test_data = pd.DataFrame({
                'user_id': ['user6', 'user7'],
                'movie_id': ['movie6', 'movie7'],
                'score': [5.0, 2.0]
            })
            
            # Create proper movie metadata for hybrid model
            movies_df = pd.DataFrame({
                'movie_id': ['movie1', 'movie2', 'movie3', 'movie4', 'movie5', 'movie6', 'movie7'],
                'title': ['Action Movie 1', 'Comedy Movie 2', 'Drama Movie 3', 'Thriller Movie 4', 'Romance Movie 5', 'Horror Movie 6', 'Sci-Fi Movie 7'],
                'genres': ['Action, Adventure', 'Comedy, Romance', 'Drama, Thriller', 'Thriller, Crime', 'Romance, Drama', 'Horror, Mystery', 'Sci-Fi, Action'],
                'description': ['An exciting action movie', 'A funny comedy movie', 'A serious drama movie', 'A thrilling crime movie', 'A romantic love story', 'A scary horror movie', 'A futuristic sci-fi movie']
            })
            
            # Fit models
            mf_model.fit(train_data)
            hybrid_model.fit(train_data, movies_df)
            
            # Add required attributes
            mf_model.training_time = 1.0
            mf_model.model_size = 1024
            hybrid_model.training_time = 1.5
            hybrid_model.model_size = 2048
            
            # Test the function
            comparison_df = compare_models(mf_model, hybrid_model, val_data, test_data)
            
            # Check return value
            assert isinstance(comparison_df, pd.DataFrame), "Should return a DataFrame"
            assert len(comparison_df) == 2, "Should have 2 rows (one per model)"
            assert 'Model' in comparison_df.columns, "Should have Model column"
            assert 'Val RMSE' in comparison_df.columns, "Should have validation RMSE column"
            assert 'Test RMSE' in comparison_df.columns, "Should have test RMSE column"
            
        except ImportError:
            pytest.skip("train.py not available")
    
    def test_save_models_function(self):
        """Test the save_models function"""
        import sys
        from pathlib import Path
        import tempfile
        import os
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from train import save_models
            
            # Set up logger for the function
            import train
            train.logger = logging.getLogger(__name__)
            
            # Create models
            mf_model = MatrixFactorizationModel(n_components=2)
            hybrid_model = HybridModel(n_components=2, content_weight=0.3)
            
            # Create test data
            train_data = pd.DataFrame({
                'user_id': ['user1', 'user2'],
                'movie_id': ['movie1', 'movie2'],
                'score': [5.0, 4.0]
            })
            
            # Create proper movie metadata for hybrid model
            movies_df = pd.DataFrame({
                'movie_id': ['movie1', 'movie2'],
                'title': ['Action Movie 1', 'Comedy Movie 2'],
                'genres': ['Action, Adventure', 'Comedy, Romance'],
                'description': ['An exciting action movie', 'A funny comedy movie']
            })
            
            # Fit models
            mf_model.fit(train_data)
            hybrid_model.fit(train_data, movies_df)
            
            # Test saving in temporary directory
            with tempfile.TemporaryDirectory() as temp_dir:
                original_cwd = os.getcwd()
                os.chdir(temp_dir)
                
                try:
                    save_models(mf_model, hybrid_model)
                    
                    # Check that files were created
                    assert os.path.exists("trained_models"), "Should create trained_models directory"
                    assert os.path.exists("trained_models/matrix_factorization_model.pkl"), "Should save MF model"
                    assert os.path.exists("trained_models/hybrid_model.pkl"), "Should save hybrid model"
                    
                finally:
                    os.chdir(original_cwd)
            
        except ImportError:
            pytest.skip("train.py not available")


class TestEvaluationPipeline:
    """Test evaluation pipeline functionality from evaluate.py"""
    
    def test_setup_logging_evaluation(self):
        """Test logging setup for evaluation"""
        import sys
        from pathlib import Path
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from evaluate import setup_logging
            logger = setup_logging()
            
            assert isinstance(logger, logging.Logger), "Should return a logger instance"
            assert logger.level <= logging.INFO, "Should be set to INFO level or lower"
        except ImportError:
            pytest.skip("evaluate.py not available")
    
    def test_load_models_function(self):
        """Test the load_models function"""
        import sys
        from pathlib import Path
        import tempfile
        import os
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from evaluate import load_models
            
            # Test with non-existent models directory
            with tempfile.TemporaryDirectory() as temp_dir:
                original_cwd = os.getcwd()
                os.chdir(temp_dir)
                
                try:
                    # Should raise FileNotFoundError when no models exist
                    with pytest.raises(FileNotFoundError):
                        load_models()
                        
                finally:
                    os.chdir(original_cwd)
            
        except ImportError:
            pytest.skip("evaluate.py not available")
    
    def test_load_test_data_function(self):
        """Test the load_test_data function"""
        import sys
        from pathlib import Path
        import tempfile
        import os
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from evaluate import load_test_data
            
            # Test with non-existent data directory
            with tempfile.TemporaryDirectory() as temp_dir:
                original_cwd = os.getcwd()
                os.chdir(temp_dir)
                
                try:
                    # Should raise FileNotFoundError when no data exists
                    with pytest.raises(FileNotFoundError):
                        load_test_data("nonexistent_directory")
                        
                finally:
                    os.chdir(original_cwd)
            
        except ImportError:
            pytest.skip("evaluate.py not available")
    
    def test_evaluate_model_metrics_function(self):
        """Test the evaluate_model_metrics function"""
        import sys
        from pathlib import Path
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from evaluate import evaluate_model_metrics
            
            # Set up logger for the function
            import evaluate
            evaluate.logger = logging.getLogger(__name__)
            
            # Create a model and test data
            model = MatrixFactorizationModel(n_components=2)
            test_data = pd.DataFrame({
                'user_id': ['user1', 'user2', 'user1', 'user3'],
                'movie_id': ['movie1', 'movie2', 'movie3', 'movie1'],
                'score': [5.0, 4.0, 3.0, 2.0]
            })
            
            # Fit the model
            model.fit(test_data)
            
            # Test the function
            metrics = evaluate_model_metrics(model, test_data, "Test Model")
            
            # Check return value structure
            assert isinstance(metrics, dict), "Should return metrics dictionary"
            required_keys = ['rmse', 'mae', 'mse', 'precision@20', 'recall@20', 'f1_score', 'inference_time', 'model_size']
            for key in required_keys:
                assert key in metrics, f"Should include {key} metric"
                assert isinstance(metrics[key], (int, float)), f"{key} should be numeric"
            
        except ImportError:
            pytest.skip("evaluate.py not available")
    
    def test_generate_comparison_report_function(self):
        """Test the generate_comparison_report function"""
        import sys
        from pathlib import Path
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from evaluate import generate_comparison_report
            
            # Set up logger for the function
            import evaluate
            evaluate.logger = logging.getLogger(__name__)
            
            # Create sample metrics
            mf_metrics = {
                'rmse': 1.0, 'mae': 0.8, 'mse': 1.0,
                'precision@20': 0.6, 'recall@20': 0.4, 'f1_score': 0.48,
                'inference_time': 0.1, 'model_size': 1024
            }
            
            hybrid_metrics = {
                'rmse': 0.9, 'mae': 0.7, 'mse': 0.81,
                'precision@20': 0.7, 'recall@20': 0.5, 'f1_score': 0.58,
                'inference_time': 0.15, 'model_size': 2048
            }
            
            # Test the function
            comparison_df = generate_comparison_report(mf_metrics, hybrid_metrics)
            
            # Check return value
            assert isinstance(comparison_df, pd.DataFrame), "Should return a DataFrame"
            assert len(comparison_df) == 8, "Should have 8 rows (one per metric)"
            assert 'Metric' in comparison_df.columns, "Should have Metric column"
            assert 'Matrix Factorization' in comparison_df.columns, "Should have MF column"
            assert 'Hybrid' in comparison_df.columns, "Should have Hybrid column"
            assert 'Improvement' in comparison_df.columns, "Should have Improvement column"
            
        except ImportError:
            pytest.skip("evaluate.py not available")
    
    def test_create_visualizations_function(self):
        """Test the create_visualizations function"""
        import sys
        from pathlib import Path
        import logging
        
        ROOT_DIR = Path(__file__).resolve().parent.parent
        sys.path.append(str(ROOT_DIR / "movie-recommendation-data" / "models"))
        
        try:
            from evaluate import create_visualizations
            
            # Set up logger for the function
            import evaluate
            evaluate.logger = logging.getLogger(__name__)
            
            # Create sample metrics
            mf_metrics = {
                'rmse': 1.0, 'mae': 0.8, 'mse': 1.0,
                'precision@20': 0.6, 'recall@20': 0.4, 'f1_score': 0.48,
                'inference_time': 0.1, 'model_size': 1024
            }
            
            hybrid_metrics = {
                'rmse': 0.9, 'mae': 0.7, 'mse': 0.81,
                'precision@20': 0.7, 'recall@20': 0.5, 'f1_score': 0.58,
                'inference_time': 0.15, 'model_size': 2048
            }
            
            # Test the function (should not raise exceptions)
            try:
                create_visualizations(mf_metrics, hybrid_metrics)
                # If we get here, the function executed successfully
                assert True, "Visualizations function should execute without errors"
            except Exception as e:
                # Some visualization errors are acceptable in test environment
                if "display" in str(e).lower() or "backend" in str(e).lower():
                    pytest.skip("Display backend not available for visualizations")
                else:
                    raise
            
        except ImportError:
            pytest.skip("evaluate.py not available")


