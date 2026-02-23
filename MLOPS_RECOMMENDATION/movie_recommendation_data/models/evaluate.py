#!/usr/bin/env python3
"""
Model Evaluation Script
Evaluates trained models and generates performance reports

This script:
1. Loads trained models from disk
2. Loads test data for evaluation
3. Generates comprehensive performance metrics
4. Creates visualizations comparing models
5. Saves detailed evaluation reports
"""

import os
import sys
import pandas as pd
import numpy as np
import time
import logging
from pathlib import Path
from sklearn.metrics import mean_squared_error, mean_absolute_error
import matplotlib.pyplot as plt
import seaborn as sns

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
            logging.FileHandler('model_evaluation.log'),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)

def load_models():
    """
    Load trained models from disk
    
    Returns:
        tuple: (mf_model, hybrid_model) - Loaded trained models
    """
    models_dir = Path("trained_models")
    
    if not models_dir.exists():
        raise FileNotFoundError("No trained models found. Run train.py first.")
    
    # Load Matrix Factorization model
    mf_model = MatrixFactorizationModel()
    mf_model.load(models_dir / "matrix_factorization_model.pkl")
    
    # Load Hybrid model
    hybrid_model = HybridModel()
    hybrid_model.load(models_dir / "hybrid_model.pkl")
    
    logger.info("Models loaded successfully")
    
    return mf_model, hybrid_model

def load_test_data(data_dir: str = "../collected data/processed"):
    """
    Load test data from the most recent processed folder
    
    Args:
        data_dir: Path to processed data directory
        
    Returns:
        pd.DataFrame: Cleaned test interaction data
    """
    data_path = Path(data_dir)
    
    # Find the most recent processed folder (timestamped folders)
    processed_folders = [f for f in data_path.iterdir() if f.is_dir()]
    if not processed_folders:
        raise FileNotFoundError(f"No processed data found in {data_dir}")
    
    # Get the latest folder by name (timestamp format: YYYYMMDD_HHMMSS)
    latest_folder = max(processed_folders, key=lambda x: x.name)
    logger.info(f"Loading test data from {latest_folder}")
    
    # Load interaction data
    test_df = pd.read_csv(latest_folder / "interactions.csv")
    
    # Clean the data (same as training preprocessing)
    test_df = test_df[test_df['score'] > 0]  # Filter valid scores
    test_df = test_df.drop_duplicates(['user_id', 'movie_id'])  # Remove duplicates
    
    logger.info(f"Loaded {len(test_df)} test interactions")
    
    return test_df

def evaluate_model_metrics(model, test_df: pd.DataFrame, model_name: str):
    """
    Evaluate model with various metrics
    """
    logger.info(f"Evaluating {model_name}...")
    
    # Basic metrics
    start_time = time.time()
    metrics = model.evaluate(test_df)
    inference_time = time.time() - start_time
    
    # Calculate additional metrics
    predictions = []
    actuals = []
    
    for _, row in test_df.iterrows():
        pred = model.predict(row['user_id'], row['movie_id'])
        predictions.append(pred)
        actuals.append(row['score'])
    
    # Calculate precision@k and recall@k for top-k recommendations
    precision_scores = []
    recall_scores = []
    
    for user_id in test_df['user_id'].unique()[:100]:  # Sample 100 users
        user_movies = test_df[test_df['user_id'] == user_id]['movie_id'].tolist()
        recommendations = model.recommend(user_id, n_recommendations=20)
        
        # Calculate precision and recall
        relevant_recommended = len(set(recommendations) & set(user_movies))
        precision = relevant_recommended / len(recommendations) if recommendations else 0
        recall = relevant_recommended / len(user_movies) if user_movies else 0
        
        precision_scores.append(precision)
        recall_scores.append(recall)
    
    avg_precision = np.mean(precision_scores)
    avg_recall = np.mean(recall_scores)
    f1_score = 2 * (avg_precision * avg_recall) / (avg_precision + avg_recall) if (avg_precision + avg_recall) > 0 else 0
    
    return {
        'rmse': metrics['rmse'],
        'mae': metrics['mae'],
        'mse': metrics['mse'],
        'precision@20': avg_precision,
        'recall@20': avg_recall,
        'f1_score': f1_score,
        'inference_time': inference_time,
        'model_size': model.get_model_size()
    }

def generate_comparison_report(mf_metrics, hybrid_metrics):
    """
    Generate detailed comparison report
    """
    logger.info("Generating comparison report...")
    
    # Create comparison table
    comparison_data = {
        'Metric': ['RMSE', 'MAE', 'MSE', 'Precision@20', 'Recall@20', 'F1-Score', 'Inference Time (s)', 'Model Size (KB)'],
        'Matrix Factorization': [
            mf_metrics['rmse'],
            mf_metrics['mae'],
            mf_metrics['mse'],
            mf_metrics['precision@20'],
            mf_metrics['recall@20'],
            mf_metrics['f1_score'],
            mf_metrics['inference_time'],
            mf_metrics['model_size'] / 1024
        ],
        'Hybrid': [
            hybrid_metrics['rmse'],
            hybrid_metrics['mae'],
            hybrid_metrics['mse'],
            hybrid_metrics['precision@20'],
            hybrid_metrics['recall@20'],
            hybrid_metrics['f1_score'],
            hybrid_metrics['inference_time'],
            hybrid_metrics['model_size'] / 1024
        ]
    }
    
    comparison_df = pd.DataFrame(comparison_data)
    
    # Add improvement columns
    comparison_df['Improvement'] = comparison_df.apply(
        lambda row: f"{((row['Hybrid'] - row['Matrix Factorization']) / row['Matrix Factorization'] * 100):.1f}%" 
        if row['Matrix Factorization'] != 0 else "N/A", axis=1
    )
    
    logger.info("\nDetailed Model Comparison:")
    logger.info(comparison_df.to_string(index=False))
    
    # Save comparison report
    comparison_df.to_csv('detailed_model_comparison.csv', index=False)
    logger.info("Detailed comparison saved to detailed_model_comparison.csv")
    
    return comparison_df

def create_visualizations(mf_metrics, hybrid_metrics):
    """
    Create visualization plots
    """
    logger.info("Creating visualizations...")
    
    # Set up the plotting style
    plt.style.use('seaborn-v0_8')
    fig, axes = plt.subplots(2, 2, figsize=(15, 12))
    
    # 1. Accuracy metrics comparison
    metrics_names = ['RMSE', 'MAE', 'MSE']
    mf_values = [mf_metrics['rmse'], mf_metrics['mae'], mf_metrics['mse']]
    hybrid_values = [hybrid_metrics['rmse'], hybrid_metrics['mae'], hybrid_metrics['mse']]
    
    x = np.arange(len(metrics_names))
    width = 0.35
    
    axes[0, 0].bar(x - width/2, mf_values, width, label='Matrix Factorization', alpha=0.8)
    axes[0, 0].bar(x + width/2, hybrid_values, width, label='Hybrid', alpha=0.8)
    axes[0, 0].set_xlabel('Metrics')
    axes[0, 0].set_ylabel('Score')
    axes[0, 0].set_title('Accuracy Metrics Comparison')
    axes[0, 0].set_xticks(x)
    axes[0, 0].set_xticklabels(metrics_names)
    axes[0, 0].legend()
    axes[0, 0].grid(True, alpha=0.3)
    
    # 2. Recommendation quality metrics
    rec_metrics_names = ['Precision@20', 'Recall@20', 'F1-Score']
    mf_rec_values = [mf_metrics['precision@20'], mf_metrics['recall@20'], mf_metrics['f1_score']]
    hybrid_rec_values = [hybrid_metrics['precision@20'], hybrid_metrics['recall@20'], hybrid_metrics['f1_score']]
    
    x = np.arange(len(rec_metrics_names))
    axes[0, 1].bar(x - width/2, mf_rec_values, width, label='Matrix Factorization', alpha=0.8)
    axes[0, 1].bar(x + width/2, hybrid_rec_values, width, label='Hybrid', alpha=0.8)
    axes[0, 1].set_xlabel('Metrics')
    axes[0, 1].set_ylabel('Score')
    axes[0, 1].set_title('Recommendation Quality Metrics')
    axes[0, 1].set_xticks(x)
    axes[0, 1].set_xticklabels(rec_metrics_names)
    axes[0, 1].legend()
    axes[0, 1].grid(True, alpha=0.3)
    
    # 3. Performance metrics
    perf_metrics_names = ['Inference Time (s)', 'Model Size (KB)']
    mf_perf_values = [mf_metrics['inference_time'], mf_metrics['model_size'] / 1024]
    hybrid_perf_values = [hybrid_metrics['inference_time'], hybrid_metrics['model_size'] / 1024]
    
    x = np.arange(len(perf_metrics_names))
    axes[1, 0].bar(x - width/2, mf_perf_values, width, label='Matrix Factorization', alpha=0.8)
    axes[1, 0].bar(x + width/2, hybrid_perf_values, width, label='Hybrid', alpha=0.8)
    axes[1, 0].set_xlabel('Metrics')
    axes[1, 0].set_ylabel('Value')
    axes[1, 0].set_title('Performance Metrics')
    axes[1, 0].set_xticks(x)
    axes[1, 0].set_xticklabels(perf_metrics_names)
    axes[1, 0].legend()
    axes[1, 0].grid(True, alpha=0.3)
    
    # 4. Overall comparison radar chart
    categories = ['RMSE', 'MAE', 'Precision@20', 'Recall@20', 'F1-Score']
    mf_scores = [mf_metrics['rmse'], mf_metrics['mae'], mf_metrics['precision@20'], 
                 mf_metrics['recall@20'], mf_metrics['f1_score']]
    hybrid_scores = [hybrid_metrics['rmse'], hybrid_metrics['mae'], hybrid_metrics['precision@20'], 
                     hybrid_metrics['recall@20'], hybrid_metrics['f1_score']]
    
    # Normalize scores for radar chart
    mf_normalized = [1 - (score - min(mf_scores)) / (max(mf_scores) - min(mf_scores)) if max(mf_scores) > min(mf_scores) else 0.5 for score in mf_scores]
    hybrid_normalized = [1 - (score - min(hybrid_scores)) / (max(hybrid_scores) - min(hybrid_scores)) if max(hybrid_scores) > min(hybrid_scores) else 0.5 for score in hybrid_scores]
    
    angles = np.linspace(0, 2 * np.pi, len(categories), endpoint=False).tolist()
    mf_normalized += mf_normalized[:1]
    hybrid_normalized += hybrid_normalized[:1]
    angles += angles[:1]
    
    axes[1, 1].plot(angles, mf_normalized, 'o-', linewidth=2, label='Matrix Factorization')
    axes[1, 1].fill(angles, mf_normalized, alpha=0.25)
    axes[1, 1].plot(angles, hybrid_normalized, 'o-', linewidth=2, label='Hybrid')
    axes[1, 1].fill(angles, hybrid_normalized, alpha=0.25)
    axes[1, 1].set_xticks(angles[:-1])
    axes[1, 1].set_xticklabels(categories)
    axes[1, 1].set_title('Overall Performance Comparison')
    axes[1, 1].legend()
    axes[1, 1].grid(True, alpha=0.3)
    
    plt.tight_layout()
    plt.savefig('model_comparison_plots.png', dpi=300, bbox_inches='tight')
    logger.info("Visualizations saved to model_comparison_plots.png")
    
    plt.show()

def main():
    """Main evaluation pipeline"""
    global logger
    logger = setup_logging()
    
    logger.info("Starting model evaluation pipeline...")
    
    try:
        # Load models and test data
        mf_model, hybrid_model = load_models()
        test_df = load_test_data()
        
        # Evaluate both models
        mf_metrics = evaluate_model_metrics(mf_model, test_df, "Matrix Factorization")
        hybrid_metrics = evaluate_model_metrics(hybrid_model, test_df, "Hybrid")
        
        # Generate comparison report
        comparison_df = generate_comparison_report(mf_metrics, hybrid_metrics)
        
        # Create visualizations
        create_visualizations(mf_metrics, hybrid_metrics)
        
        logger.info("Evaluation pipeline completed successfully!")
        
        # Determine best model
        if mf_metrics['rmse'] < hybrid_metrics['rmse']:
            logger.info("Matrix Factorization model performs better")
            return mf_model, mf_metrics
        else:
            logger.info("Hybrid model performs better")
            return hybrid_model, hybrid_metrics
            
    except Exception as e:
        logger.error(f"Evaluation pipeline failed: {e}")
        raise

if __name__ == "__main__":
    best_model, best_metrics = main()