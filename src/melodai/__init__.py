"""MelodAI: hybrid (content-based + retrieval) music recommendation."""
from .models import Recommendation, Song, UserProfile
from .pipeline import RecommendationPipeline, Result

__all__ = ["Recommendation", "RecommendationPipeline", "Result", "Song", "UserProfile"]
