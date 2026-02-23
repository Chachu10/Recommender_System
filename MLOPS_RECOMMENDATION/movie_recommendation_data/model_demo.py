#!/usr/bin/env python3
"""
Model Inference Demo
Shows how to load and use trained models for recommendations
"""

import os
import sys
import argparse
from pathlib import Path

# Add models to path
sys.path.append(os.path.join(os.path.dirname(__file__), "models"))

from matrix_factorization.model import MatrixFactorizationModel
from hybrid.model import HybridModel

def load_models():
    """Load trained models"""
    models_dir = Path("models/trained_models")
    
    if not models_dir.exists():
        print(f"No trained models found in {models_dir}")
        return None, None
    
    # Load Matrix Factorization model
    mf_model = MatrixFactorizationModel()
    mf_model.load(models_dir / "matrix_factorization_model.pkl")
    
    # Load Hybrid model
    hybrid_model = HybridModel()
    hybrid_model.load(models_dir / "hybrid_model.pkl")
    
    return mf_model, hybrid_model

def main():
    parser = argparse.ArgumentParser(description="Get movie recommendations")
    parser.add_argument("user_id", help="User ID to get recommendations for")
    parser.add_argument("--model", choices=["mf", "hybrid"], default="hybrid", 
                        help="Model to use (default: hybrid)")
    parser.add_argument("--count", type=int, default=20, 
                        help="Number of recommendations (default: 20)")
    args = parser.parse_args()
    
    # Load models
    mf_model, hybrid_model = load_models()
    if mf_model is None or hybrid_model is None:
        print("Failed to load models. Run train.py first.")
        return
    
    # Get recommendations
    if args.model == "mf":
        model = mf_model
        print(f"Using Matrix Factorization model for user {args.user_id}")
    else:
        model = hybrid_model
        print(f"Using Hybrid model for user {args.user_id}")
    
    recommendations = model.recommend(args.user_id, args.count)
    
    # Print recommendations
    print("\nTop recommendations:")
    for i, movie_id in enumerate(recommendations):
        print(f"{i+1}. {movie_id}")
    
    # Print as comma-separated list (format for HTTP service)
    print("\nAs comma-separated list:")
    print(",".join(recommendations))

if __name__ == "__main__":
    main()
