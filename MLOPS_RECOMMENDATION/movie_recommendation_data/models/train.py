#!/usr/bin/env python3
"""
Model Training Script
Trains both Matrix Factorization and Hybrid models and compares them

This script:
1. Loads processed interaction data
2. Splits data into train/validation/test sets (60/20/20)
3. Trains both Matrix Factorization and Hybrid models
4. Evaluates models on validation and test sets
5. Compares performance metrics and saves results
6. Saves trained models for later use
"""

import os
import sys
import pandas as pd
import numpy as np
import time
import logging
from pathlib import Path
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_squared_error, mean_absolute_error

# Add models to path so we can import our custom model classes
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from matrix_factorization.model import MatrixFactorizationModel
from hybrid.model import HybridModel

def setup_logging():
    """Setup logging configuration"""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler('model_training.log'),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)

def load_data(data_dir: str = "../collected data/processed"):
    """
    Load data from the most recent processed folder
    
    Args:
        data_dir: Path to processed data directory
        
    Returns:
        tuple: (interactions_df, movies_df, users_df) - DataFrames with interaction data
    """
    data_path = Path(data_dir)
    
    # Find the most recent processed folder (timestamped folders)
    processed_folders = [f for f in data_path.iterdir() if f.is_dir()]
    if not processed_folders:
        raise FileNotFoundError(f"No processed data found in {data_dir}")
    
    # Get the latest folder by name (timestamp format: YYYYMMDD_HHMMSS)
    latest_folder = max(processed_folders, key=lambda x: x.name)
    logger.info(f"Loading data from {latest_folder}")
    
    # Load the three main datasets
    interactions_df = pd.read_csv(latest_folder / "interactions.csv")  # User-movie interactions
    movies_df = pd.read_csv(latest_folder / "movies.csv")             # Movie metadata
    users_df = pd.read_csv(latest_folder / "users.csv")               # User metadata
    
    logger.info(f"Loaded {len(interactions_df)} interactions, {len(movies_df)} movies, {len(users_df)} users")
    
    return interactions_df, movies_df, users_df

def prepare_interactions(interactions_df: pd.DataFrame):
    """
    Clean and prepare interaction data for training
    
    Args:
        interactions_df: Raw interaction data
        
    Returns:
        pd.DataFrame: Cleaned interaction data ready for training
    """
    # Filter out invalid interactions (score must be > 0)
    interactions_df = interactions_df[interactions_df['score'] > 0]
    
    # Remove duplicate user-movie pairs (keep first occurrence)
    interactions_df = interactions_df.drop_duplicates(['user_id', 'movie_id'])
    
    logger.info(f"Prepared {len(interactions_df)} valid interactions")
    
    return interactions_df

def train_matrix_factorization(interactions_df: pd.DataFrame):
    """
    Train Matrix Factorization model using SVD-based collaborative filtering
    
    Args:
        interactions_df: User-movie interaction data
        
    Returns:
        tuple: (trained_model, training_time, model_size)
    """
    logger.info("Training Matrix Factorization model...")
    
    start_time = time.time()
    # Create and train the model (50 latent factors)
    model = MatrixFactorizationModel(n_components=50)
    model.fit(interactions_df)
    training_time = time.time() - start_time
    
    # Calculate model size for comparison
    model_size = model.get_model_size()
    
    logger.info(f"Matrix Factorization training completed in {training_time:.2f} seconds")
    logger.info(f"Model size: {model_size / 1024:.2f} KB")
    
    return model, training_time, model_size

def train_hybrid_model(interactions_df: pd.DataFrame, movies_df: pd.DataFrame):
    """
    Train Hybrid model combining content-based and collaborative filtering
    
    Args:
        interactions_df: User-movie interaction data
        movies_df: Movie metadata for content features
        
    Returns:
        tuple: (trained_model, training_time, model_size)
    """
    logger.info("Training Hybrid model...")
    
    start_time = time.time()
    # Create hybrid model (30% content, 70% collaborative)
    model = HybridModel(n_components=50, content_weight=0.3)
    model.fit(interactions_df, movies_df)
    training_time = time.time() - start_time
    
    # Calculate model size for comparison
    model_size = model.get_model_size()
    
    logger.info(f"Hybrid model training completed in {training_time:.2f} seconds")
    logger.info(f"Model size: {model_size / 1024:.2f} KB")
    
    return model, training_time, model_size

def evaluate_model_performance(model, test_df: pd.DataFrame, model_name: str):
    """
    Evaluate model performance on test data
    
    Args:
        model: Trained model to evaluate
        test_df: Test dataset
        model_name: Name for logging
        
    Returns:
        tuple: (metrics_dict, inference_time)
    """
    logger.info(f"Evaluating {model_name}...")
    
    start_time = time.time()
    # Get RMSE, MAE, MSE metrics
    metrics = model.evaluate(test_df)
    inference_time = time.time() - start_time
    
    logger.info(f"{model_name} evaluation completed in {inference_time:.2f} seconds")
    logger.info(f"RMSE: {metrics['rmse']:.4f}, MAE: {metrics['mae']:.4f}")
    
    return metrics, inference_time

def compare_models(mf_model, hybrid_model, val_df: pd.DataFrame, test_df: pd.DataFrame):
    """
    Compare both models on validation and test sets
    
    Args:
        mf_model: Trained Matrix Factorization model
        hybrid_model: Trained Hybrid model
        val_df: Validation dataset
        test_df: Test dataset
        
    Returns:
        pd.DataFrame: Comparison results table
    """
    logger.info("Comparing models...")
    
    # Evaluate both models on validation set (for model selection)
    mf_val_metrics, mf_val_inference_time = evaluate_model_performance(mf_model, val_df, "Matrix Factorization (Val)")
    hybrid_val_metrics, hybrid_val_inference_time = evaluate_model_performance(hybrid_model, val_df, "Hybrid (Val)")
    
    # Evaluate both models on test set (for final performance assessment)
    mf_test_metrics, mf_test_inference_time = evaluate_model_performance(mf_model, test_df, "Matrix Factorization (Test)")
    hybrid_test_metrics, hybrid_test_inference_time = evaluate_model_performance(hybrid_model, test_df, "Hybrid (Test)")
    
    # Create comprehensive comparison table
    comparison_data = {
        'Model': ['Matrix Factorization', 'Hybrid'],
        'Val RMSE': [mf_val_metrics['rmse'], hybrid_val_metrics['rmse']],      # Validation metrics
        'Val MAE': [mf_val_metrics['mae'], hybrid_val_metrics['mae']],
        'Test RMSE': [mf_test_metrics['rmse'], hybrid_test_metrics['rmse']],    # Test metrics (final performance)
        'Test MAE': [mf_test_metrics['mae'], hybrid_test_metrics['mae']],
        'Training Time (s)': [mf_model.training_time, hybrid_model.training_time],  # Efficiency metrics
        'Val Inference Time (s)': [mf_val_inference_time, hybrid_val_inference_time],
        'Test Inference Time (s)': [mf_test_inference_time, hybrid_test_inference_time],
        'Model Size (KB)': [mf_model.model_size / 1024, hybrid_model.model_size / 1024]  # Storage requirements
    }
    
    comparison_df = pd.DataFrame(comparison_data)
    
    # Display results in console
    logger.info("\nModel Comparison:")
    logger.info(comparison_df.to_string(index=False))
    
    # Save comparison results to CSV for later analysis
    comparison_df.to_csv('model_comparison.csv', index=False)
    logger.info("Comparison results saved to model_comparison.csv")
    
    return comparison_df

def save_models(mf_model, hybrid_model):
    """
    Save trained models to disk for later use
    
    Args:
        mf_model: Trained Matrix Factorization model
        hybrid_model: Trained Hybrid model
    """
    logger.info("Saving models...")
    
    # Create models directory if it doesn't exist
    models_dir = Path("trained_models")
    models_dir.mkdir(exist_ok=True)
    
    # Save both models as pickle files
    mf_model.save(models_dir / "matrix_factorization_model.pkl")
    hybrid_model.save(models_dir / "hybrid_model.pkl")
    
    logger.info("Models saved to trained_models/")

def main():
    """
    Main training pipeline - orchestrates the entire model training process
    
    Returns:
        Best performing model based on test RMSE
    """
    global logger
    logger = setup_logging()
    
    logger.info("Starting model training pipeline...")
    
    try:
        # Step 1: Load and prepare data
        interactions_df, movies_df, users_df = load_data()
        interactions_df = prepare_interactions(interactions_df)
        
        # Step 2: Split data into train/validation/test (60/20/20)
        train_df, temp_df = train_test_split(
            interactions_df, 
            test_size=0.4, 
            random_state=42
        )
        val_df, test_df = train_test_split(
            temp_df, 
            test_size=0.5, 
            random_state=42
        )
        
        logger.info(f"Train set: {len(train_df)}, Validation set: {len(val_df)}, Test set: {len(test_df)}")
        
        # Step 3: Train both models
        mf_model, mf_training_time, mf_model_size = train_matrix_factorization(train_df)
        hybrid_model, hybrid_training_time, hybrid_model_size = train_hybrid_model(train_df, movies_df)
        
        # Step 4: Add training metrics to models for comparison
        mf_model.training_time = mf_training_time
        mf_model.model_size = mf_model_size
        hybrid_model.training_time = hybrid_training_time
        hybrid_model.model_size = hybrid_model_size
        
        # Step 5: Compare models on validation and test sets
        comparison_df = compare_models(mf_model, hybrid_model, val_df, test_df)
        
        # Step 6: Save trained models for later use
        save_models(mf_model, hybrid_model)
        
        logger.info("Training pipeline completed successfully!")
        
        # Step 7: Return the better model based on test RMSE
        if mf_model.evaluate(test_df)['rmse'] < hybrid_model.evaluate(test_df)['rmse']:
            logger.info("Matrix Factorization model performs better")
            return mf_model
        else:
            logger.info("Hybrid model performs better")
            return hybrid_model
            
    except Exception as e:
        logger.error(f"Training pipeline failed: {e}")
        raise

if __name__ == "__main__":
    best_model = main()