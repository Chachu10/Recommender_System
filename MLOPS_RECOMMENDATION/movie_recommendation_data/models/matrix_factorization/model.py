#!/usr/bin/env python3
"""
Matrix Factorization Model for Movie Recommendations
Uses SVD-based collaborative filtering approach

This model:
1. Creates a user-movie interaction matrix
2. Applies SVD to find latent factors
3. Uses matrix factorization for recommendations
4. Provides rating predictions and top-N recommendations
"""

import numpy as np
import pandas as pd
from sklearn.decomposition import TruncatedSVD
from sklearn.metrics import mean_squared_error, mean_absolute_error
import pickle
import time
import os
from typing import List, Tuple, Dict, Optional
import logging

class MatrixFactorizationModel:
    """
    Matrix Factorization model using SVD for collaborative filtering
    """
    
    def __init__(self, n_components: int = 50, random_state: int = 42):
        self.n_components = n_components
        self.random_state = random_state
        self.svd = TruncatedSVD(n_components=n_components, random_state=random_state)
        self.user_encoder = None
        self.movie_encoder = None
        self.user_movie_matrix = None
        self.is_fitted = False
        self.logger = logging.getLogger(__name__)
        
    def _prepare_data(self, interactions_df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Prepare user-item interaction matrix for SVD
        """
        # Create user and movie encoders
        unique_users = sorted(interactions_df['user_id'].unique())
        unique_movies = sorted(interactions_df['movie_id'].unique())
        
        self.user_encoder = {user: idx for idx, user in enumerate(unique_users)}
        self.movie_encoder = {movie: idx for idx, movie in enumerate(unique_movies)}
        
        # Create interaction matrix
        n_users = len(unique_users)
        n_movies = len(unique_movies)
        
        # Initialize matrix with zeros
        matrix = np.zeros((n_users, n_movies))
        
        # Fill matrix with interaction scores
        for _, row in interactions_df.iterrows():
            user_idx = self.user_encoder[row['user_id']]
            movie_idx = self.movie_encoder[row['movie_id']]
            matrix[user_idx, movie_idx] = row['score']
            
        return matrix, unique_users, unique_movies
    
    def fit(self, interactions_df: pd.DataFrame) -> 'MatrixFactorizationModel':
        """
        Train the matrix factorization model
        """
        start_time = time.time()
        self.logger.info(f"Training Matrix Factorization model with {self.n_components} components...")
        
        # Prepare data
        self.user_movie_matrix, self.unique_users, self.unique_movies = self._prepare_data(interactions_df)
        
        # Fit SVD
        self.svd.fit(self.user_movie_matrix)
        self.is_fitted = True
        
        training_time = time.time() - start_time
        self.logger.info(f"Training completed in {training_time:.2f} seconds")
        
        return self
    
    def predict(self, user_id: str, movie_id: str) -> float:
        """
        Predict rating for a specific user-movie pair
        """
        if not self.is_fitted:
            raise ValueError("Model must be fitted before making predictions")
            
        if user_id not in self.user_encoder or movie_id not in self.movie_encoder:
            return 0.0  # Return neutral score for unknown user/movie
            
        user_idx = self.user_encoder[user_id]
        movie_idx = self.movie_encoder[movie_id]
        
        # Get user and movie factors
        user_factors = self.svd.transform(self.user_movie_matrix[user_idx:user_idx+1])
        movie_factors = self.svd.components_[:, movie_idx]
        
        # Predict rating
        prediction = np.dot(user_factors[0], movie_factors)
        return float(prediction)
    
    def recommend(self, user_id: str, n_recommendations: int = 20) -> List[str]:
        """
        Generate movie recommendations for a user
        """
        if not self.is_fitted:
            raise ValueError("Model must be fitted before making recommendations")
            
        if user_id not in self.user_encoder:
            # Return popular movies for new users
            return self._get_popular_movies(n_recommendations)
        
        user_idx = self.user_encoder[user_id]
        
        # Get user factors
        user_factors = self.svd.transform(self.user_movie_matrix[user_idx:user_idx+1])
        
        # Compute scores for all movies
        scores = np.dot(user_factors, self.svd.components_)
        
        # Get top recommendations
        top_indices = np.argsort(scores[0])[::-1][:n_recommendations]
        
        # Convert back to movie IDs
        recommendations = [self.unique_movies[idx] for idx in top_indices]
        
        return recommendations
    
    def _get_popular_movies(self, n_recommendations: int) -> List[str]:
        """
        Get popular movies for cold start users
        """
        # Calculate movie popularity (sum of interactions)
        movie_popularity = np.sum(self.user_movie_matrix, axis=0)
        top_indices = np.argsort(movie_popularity)[::-1][:n_recommendations]
        return [self.unique_movies[idx] for idx in top_indices]
    
    def evaluate(self, test_df: pd.DataFrame) -> Dict[str, float]:
        """
        Evaluate model on test set
        """
        if not self.is_fitted:
            raise ValueError("Model must be fitted before evaluation")
        
        predictions = []
        actuals = []
        
        for _, row in test_df.iterrows():
            pred = self.predict(row['user_id'], row['movie_id'])
            predictions.append(pred)
            actuals.append(row['score'])
        
        mse = mean_squared_error(actuals, predictions)
        mae = mean_absolute_error(actuals, predictions)
        rmse = np.sqrt(mse)
        
        return {
            'mse': mse,
            'mae': mae,
            'rmse': rmse
        }
    
    def get_model_size(self) -> int:
        """
        Get model size in bytes
        """
        if not self.is_fitted:
            return 0
        
        # Calculate size of SVD components
        components_size = self.svd.components_.nbytes
        user_encoder_size = len(str(self.user_encoder))
        movie_encoder_size = len(str(self.movie_encoder))
        
        return components_size + user_encoder_size + movie_encoder_size
    
    def save(self, filepath: str):
        """
        Save model to disk
        """
        model_data = {
            'svd': self.svd,
            'user_encoder': self.user_encoder,
            'movie_encoder': self.movie_encoder,
            'unique_users': self.unique_users,
            'unique_movies': self.unique_movies,
            'user_movie_matrix': self.user_movie_matrix,
            'n_components': self.n_components,
            'is_fitted': self.is_fitted
        }
        
        with open(filepath, 'wb') as f:
            pickle.dump(model_data, f)
        
        self.logger.info(f"Model saved to {filepath}")
    
    def load(self, filepath: str):
        """
        Load model from disk (supports both dict and object formats)
        """
        with open(filepath, 'rb') as f:
            model_data = pickle.load(f)

        # Case 1: saved as full MFRecommender object (pipeline output)
        if hasattr(model_data, "recommend"):
            # store object directly
            self.svd = getattr(model_data, "svd", None)
            self.user_encoder = getattr(model_data, "user_index", None)
            self.movie_encoder = getattr(model_data, "item_index", None)
            self.unique_users = list(self.user_encoder.keys()) if self.user_encoder else []
            self.unique_movies = list(self.movie_encoder.keys()) if self.movie_encoder else []
            self.is_fitted = True
            self.logger.info(f"Loaded MFRecommender object from {filepath}")
            return self

        # Case 2: saved as dict (from this same class)
        if isinstance(model_data, dict):
            self.svd = model_data['svd']
            self.user_encoder = model_data['user_encoder']
            self.movie_encoder = model_data['movie_encoder']
            self.unique_users = model_data['unique_users']
            self.unique_movies = model_data['unique_movies']
            self.user_movie_matrix = model_data['user_movie_matrix']
            self.n_components = model_data['n_components']
            self.is_fitted = model_data['is_fitted']
            self.logger.info(f"Loaded model dictionary from {filepath}")
            return self

        raise TypeError(f"Unsupported pickle format: {type(model_data)}")
