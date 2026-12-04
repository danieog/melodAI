"""MelodAI: hybrid (content-based + retrieval) music recommendation.

Names are loaded on first use, so each service imports only its own stage.
"""
from importlib import import_module

_HOMES = {
    "Recommendation": "models",
    "RecommendationPipeline": "pipeline",
    "Result": "pipeline",
    "Song": "models",
    "UserProfile": "models",
}
__all__ = sorted(_HOMES)


def __getattr__(name):
    if name not in _HOMES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(import_module(f".{_HOMES[name]}", __name__), name)
