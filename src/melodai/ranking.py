"""Content-based scoring, confidence and diversity re-ranking. No I/O."""
from typing import Dict, List, Optional, Tuple

from .models import Recommendation, Song, UserProfile

STRATEGIES: Dict[str, Dict[str, float]] = {
    "balanced": {"genre": 0.35, "mood": 0.25, "energy": 0.25, "acousticness": 0.15},
    "genre_first": {"genre": 0.60, "mood": 0.10, "energy": 0.20, "acousticness": 0.10},
    "mood_first": {"genre": 0.10, "mood": 0.60, "energy": 0.20, "acousticness": 0.10},
}

SEMANTIC_WEIGHT = 0.30  # share of the hybrid score taken by semantic similarity
FEEDBACK_ADJUSTMENT = 0.10

# Cosine similarities from all-MiniLM-L6-v2 are rarely near 1, so this range
# is stretched to 0-1. Chosen by hand, not fitted.
SIMILARITY_FLOOR = 0.15
SIMILARITY_CEILING = 0.60


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def semantic_strength(similarity: float) -> float:
    return _clamp((similarity - SIMILARITY_FLOOR) / (SIMILARITY_CEILING - SIMILARITY_FLOOR))


def content_score(
    profile: UserProfile, song: Song, strategy: str = "balanced"
) -> Tuple[Optional[float], List[str]]:
    """Score a song on the preferences the user supplied.

    Weights are renormalised over those preferences, so leaving one blank does
    not lower the score. Returns None as the score if none were supplied.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy: {strategy}")
    weights = STRATEGIES[strategy]
    parts: Dict[str, float] = {}
    reasons: List[str] = []

    for name in ("genre", "mood"):
        wanted = getattr(profile, name)
        if wanted is None:
            continue
        actual = getattr(song, name)
        matched = wanted.casefold() == actual.casefold()
        parts[name] = 1.0 if matched else 0.0
        reasons.append(
            f"{name.title()} matches ({actual})"
            if matched
            else f"{name.title()} differs ({actual}, you asked for {wanted})"
        )

    for name in ("energy", "acousticness"):
        wanted = getattr(profile, name)
        if wanted is None:
            continue
        actual = getattr(song, name)
        parts[name] = 1.0 - abs(wanted - actual)
        reasons.append(f"{name.title()} {actual * 10:.1f}/10 (target {wanted * 10:.1f})")

    if not parts:
        return None, reasons

    total = sum(weights[name] for name in parts)
    score = sum(weights[name] * value for name, value in parts.items()) / total

    title = song.title.casefold()
    if title in {t.casefold() for t in profile.liked}:
        score += FEEDBACK_ADJUSTMENT
        reasons.append("You liked this song before")
    elif title in {t.casefold() for t in profile.skipped}:
        score -= FEEDBACK_ADJUSTMENT
        reasons.append("You skipped this song before")

    return _clamp(score), reasons


def completeness(profile: UserProfile) -> float:
    """How much the user told us, from 0 to 1. Free text counts double."""
    given = sum(
        value is not None
        for value in (profile.genre, profile.mood, profile.energy, profile.acousticness)
    )
    return min(1.0, (given + (2 if profile.vibe else 0)) / 4)


def score_candidate(
    profile: UserProfile,
    song: Song,
    similarity: Optional[float],
    strategy: str = "balanced",
) -> Recommendation:
    """Blend the content score and semantic similarity, and rate confidence."""
    content, reasons = content_score(profile, song, strategy)
    semantic = None if similarity is None else semantic_strength(similarity)

    if similarity is not None:
        reasons.append(f"Semantic similarity to your request: {similarity:.2f}")

    if content is not None and semantic is not None:
        score = (1 - SEMANTIC_WEIGHT) * content + SEMANTIC_WEIGHT * semantic
        agreement = 1 - abs(content - semantic)
    elif content is not None or semantic is not None:
        score = content if content is not None else semantic
        agreement = 0.5  # only one signal, so nothing to cross-check
    else:
        # Nothing to match against: fall back to popularity and say so.
        reasons.append("No preferences to match, so this is ranked by popularity")
        # Score 0 ties every song, so sort_key orders them by popularity.
        return Recommendation(song, 0.0, None, None, 0.1, reasons)

    confidence = score * (0.5 + 0.25 * completeness(profile) + 0.25 * agreement)
    return Recommendation(song, _clamp(score), content, semantic, _clamp(confidence), reasons)


def sort_key(rec: Recommendation) -> Tuple[float, int, int]:
    """Best score first; popularity, then id, break ties."""
    return (-rec.score, -rec.song.popularity, rec.song.id)


def diversity_rerank(
    ranked: List[Recommendation],
    k: int,
    max_per_artist: int = 2,
    max_per_genre: Optional[int] = 3,
) -> List[Recommendation]:
    """Greedily pick k results from a sorted list, limiting repeats.

    If the limits leave slots empty, the best passed-over songs fill them.
    """
    if k <= 0:
        return []
    artists: Dict[str, int] = {}
    genres: Dict[str, int] = {}
    selected: List[Recommendation] = []
    overflow: List[Recommendation] = []

    for rec in ranked:
        artist, genre = rec.song.artist, rec.song.genre
        too_many_artist = artists.get(artist, 0) >= max_per_artist
        too_many_genre = max_per_genre is not None and genres.get(genre, 0) >= max_per_genre
        if too_many_artist or too_many_genre:
            overflow.append(rec)
            continue
        artists[artist] = artists.get(artist, 0) + 1
        genres[genre] = genres.get(genre, 0) + 1
        selected.append(rec)
        if len(selected) == k:
            return selected

    return selected + overflow[: k - len(selected)]
