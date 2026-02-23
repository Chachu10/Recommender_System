#!/usr/bin/env python3
"""
Hybrid Content-Based + Collaborative Model for Movie Recommendations
Combines content-based filtering with collaborative filtering

This model:
1. Uses TF-IDF on movie metadata for content-based filtering
2. Uses SVD for collaborative filtering
3. Combines both approaches with weighted scores
4. Provides more diverse and accurate recommendations
"""

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.decomposition import TruncatedSVD
from sklearn.metrics import mean_squared_error, mean_absolute_error
import pickle
import time
import logging
from typing import List, Tuple, Dict, Optional

class HybridModel:
    """
    Hybrid model combining content-based and collaborative filtering
    """
    
    def __init__(self, n_components: int = 50, content_weight: float = 0.3, random_state: int = 42):
        self.n_components = n_components
        self.content_weight = content_weight
        self.collaborative_weight = 1.0 - content_weight
        self.random_state = random_state
        
        # Content-based components
        self.tfidf = TfidfVectorizer(max_features=1000, stop_words='english')
        self.movie_features = None
        self.movie_similarity_matrix = None
        
        # Collaborative components
        self.svd = TruncatedSVD(n_components=n_components, random_state=random_state)
        self.user_encoder = None
        self.movie_encoder = None
        self.user_movie_matrix = None
        
        self.is_fitted = False
        self.logger = logging.getLogger(__name__)
    
    def _prepare_content_features(self, movies_df: pd.DataFrame) -> np.ndarray:
        """
        Prepare content features from movie metadata
        """
        # If no movie metadata, create dummy features
        if movies_df.empty or len(movies_df) == 0:
            # Create dummy features for movies in interactions
            unique_movies = self.unique_movies if hasattr(self, 'unique_movies') else []
            text_features = [f"movie_{movie_id}" for movie_id in unique_movies]
        else:
            # Combine text features
            text_features = []
            for _, movie in movies_df.iterrows():
                # Combine title, genres, and overview
                title = str(movie.get('title', ''))
                genres = str(movie.get('genres', ''))
                overview = str(movie.get('overview', ''))
                
                combined_text = f"{title} {genres} {overview}"
                text_features.append(combined_text)
        
        # Create TF-IDF features
        tfidf_matrix = self.tfidf.fit_transform(text_features)
        return tfidf_matrix.toarray()
    
    def _prepare_collaborative_data(self, interactions_df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Prepare user-item interaction matrix for collaborative filtering
        """
        # Create user and movie encoders
        unique_users = sorted(interactions_df['user_id'].unique())
        unique_movies = sorted(interactions_df['movie_id'].unique())
        
        self.user_encoder = {user: idx for idx, user in enumerate(unique_users)}
        self.movie_encoder = {movie: idx for idx, movie in enumerate(unique_movies)}
        
        # Create interaction matrix
        n_users = len(unique_users)
        n_movies = len(unique_movies)
        
        matrix = np.zeros((n_users, n_movies))
        
        for _, row in interactions_df.iterrows():
            user_idx = self.user_encoder[row['user_id']]
            movie_idx = self.movie_encoder[row['movie_id']]
            matrix[user_idx, movie_idx] = row['score']
            
        return matrix, unique_users, unique_movies
    
    def fit(self, interactions_df: pd.DataFrame, movies_df: pd.DataFrame) -> 'HybridModel':
        """
        Train the hybrid model
        """
        start_time = time.time()
        self.logger.info("Training Hybrid model...")
        
        # Prepare collaborative data first to get unique_movies
        self.logger.info("Preparing collaborative features...")
        self.user_movie_matrix, self.unique_users, self.unique_movies = self._prepare_collaborative_data(interactions_df)
        
        # Prepare content features
        self.logger.info("Preparing content features...")
        self.movie_features = self._prepare_content_features(movies_df)
        
        # Calculate movie similarity matrix
        self.movie_similarity_matrix = cosine_similarity(self.movie_features)
        
        # Fit collaborative model
        self.svd.fit(self.user_movie_matrix)
        
        self.is_fitted = True
        
        training_time = time.time() - start_time
        self.logger.info(f"Training completed in {training_time:.2f} seconds")
        
        return self
    
    def _get_content_scores(self, user_id: str, movie_ids: List[str]) -> np.ndarray:
        """
        Get content-based scores for movies
        """
        if user_id not in self.user_encoder:
            # For new users, return uniform scores
            return np.ones(len(movie_ids)) * 0.5
        
        user_idx = self.user_encoder[user_id]
        user_movies = self.user_movie_matrix[user_idx]
        
        # Find movies the user has interacted with
        user_movie_indices = np.where(user_movies > 0)[0]
        
        if len(user_movie_indices) == 0:
            return np.ones(len(movie_ids)) * 0.5
        
        # Get content features for user's movies
        if self.movie_features is not None:
            user_movie_features = self.movie_features[user_movie_indices]
            # Calculate average user profile
            user_profile = np.mean(user_movie_features, axis=0)
        else:
            return np.ones(len(movie_ids)) * 0.5
        
        # Calculate content scores for target movies
        content_scores = []
        for movie_id in movie_ids:
            if movie_id in self.movie_encoder and self.movie_features is not None:
                movie_idx = self.movie_encoder[movie_id]
                movie_features = self.movie_features[movie_idx]
                similarity = cosine_similarity([user_profile], [movie_features])[0][0]
                content_scores.append(similarity)
            else:
                content_scores.append(0.0)
        
        return np.array(content_scores)
    
    def _get_collaborative_scores(self, user_id: str, movie_ids: List[str]) -> np.ndarray:
        """
        Get collaborative filtering scores for movies
        """
        if user_id not in self.user_encoder:
            # For new users, return popular movies
            if self.user_movie_matrix is not None:
                movie_popularity = np.sum(self.user_movie_matrix, axis=0)
                scores = []
                for movie_id in movie_ids:
                    if movie_id in self.movie_encoder:
                        movie_idx = self.movie_encoder[movie_id]
                        scores.append(movie_popularity[movie_idx])
                    else:
                        scores.append(0.0)
                return np.array(scores)
            else:
                return np.zeros(len(movie_ids))
        
        user_idx = self.user_encoder[user_id]
        user_factors = self.svd.transform(self.user_movie_matrix[user_idx:user_idx+1])
        
        scores = []
        for movie_id in movie_ids:
            if movie_id in self.movie_encoder and self.svd.components_ is not None:
                movie_idx = self.movie_encoder[movie_id]
                movie_factors = self.svd.components_[:, movie_idx]
                score = np.dot(user_factors[0], movie_factors)
                scores.append(score)
            else:
                scores.append(0.0)
        
        return np.array(scores)
    
    def predict(self, user_id: str, movie_id: str) -> float:
        """
        Predict rating for a specific user-movie pair
        """
        if not self.is_fitted:
            raise ValueError("Model must be fitted before making predictions")
        
        # Get content and collaborative scores
        content_score = self._get_content_scores(user_id, [movie_id])[0]
        collaborative_score = self._get_collaborative_scores(user_id, [movie_id])[0]
        
        # Combine scores
        prediction = (self.content_weight * content_score + 
                     self.collaborative_weight * collaborative_score)
        
        return float(prediction)
    
    def recommend(self, user_id: str, n_recommendations: int = 20) -> List[str]:
        """
        Generate movie recommendations for a user
        """
        if not self.is_fitted:
            raise ValueError("Model must be fitted before making recommendations")
        
        # Get all available movies
        available_movies = self.unique_movies.copy()
        
        # Get content and collaborative scores
        content_scores = self._get_content_scores(user_id, available_movies)
        collaborative_scores = self._get_collaborative_scores(user_id, available_movies)
        
        # Normalize scores
        if np.max(content_scores) > 0:
            content_scores = content_scores / np.max(content_scores)
        if np.max(collaborative_scores) > 0:
            collaborative_scores = collaborative_scores / np.max(collaborative_scores)
        
        # Combine scores
        combined_scores = (self.content_weight * content_scores + 
                          self.collaborative_weight * collaborative_scores)
        
        # Get top recommendations
        top_indices = np.argsort(combined_scores)[::-1][:n_recommendations]
        
        return [available_movies[idx] for idx in top_indices]
    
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
        
        # Calculate size of all components
        svd_size = self.svd.components_.nbytes
        tfidf_size = len(str(self.tfidf.vocabulary_))
        similarity_size = self.movie_similarity_matrix.nbytes
        user_encoder_size = len(str(self.user_encoder))
        movie_encoder_size = len(str(self.movie_encoder))
        
        return svd_size + tfidf_size + similarity_size + user_encoder_size + movie_encoder_size
    
    def save(self, filepath: str):
        """
        Save model to disk
        """
        model_data = {
            'svd': self.svd,
            'tfidf': self.tfidf,
            'movie_features': self.movie_features,
            'movie_similarity_matrix': self.movie_similarity_matrix,
            'user_encoder': self.user_encoder,
            'movie_encoder': self.movie_encoder,
            'unique_users': self.unique_users,
            'unique_movies': self.unique_movies,
            'user_movie_matrix': self.user_movie_matrix,
            'n_components': self.n_components,
            'content_weight': self.content_weight,
            'is_fitted': self.is_fitted
        }
        
        with open(filepath, 'wb') as f:
            pickle.dump(model_data, f)
        
        self.logger.info(f"Model saved to {filepath}")
    
    def load(self, filepath: str):
        """
        Load model from disk
        """
        with open(filepath, 'rb') as f:
            model_data = pickle.load(f)
        
        self.svd = model_data['svd']
        self.tfidf = model_data['tfidf']
        self.movie_features = model_data['movie_features']
        self.movie_similarity_matrix = model_data['movie_similarity_matrix']
        self.user_encoder = model_data['user_encoder']
        self.movie_encoder = model_data['movie_encoder']
        self.unique_users = model_data['unique_users']
        self.unique_movies = model_data['unique_movies']
        self.user_movie_matrix = model_data['user_movie_matrix']
        self.n_components = model_data['n_components']
        self.content_weight = model_data['content_weight']
        self.is_fitted = model_data['is_fitted']
        
        self.logger.info(f"Model loaded from {filepath}")
