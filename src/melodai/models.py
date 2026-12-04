"""Data types shared by every stage of the pipeline."""
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass(frozen=True)
class Song:
    id: int
    title: str
    artist: str
    genre: str
    mood: str
    energy: float  # 0-1
    acousticness: float  # 0-1
    tempo_bpm: float = 0.0
    valence: float = 0.5
    danceability: float = 0.5
    popularity: int = 50  # 0-100
    release_decade: Optional[int] = None
    mood_tags: str = ""  # pipe-separated
    explicit: bool = False
    duration_sec: int = 0
    youtube_url: str = ""


@dataclass
class UserProfile:
    """A listener's preferences. Every field is optional."""

    genre: Optional[str] = None
    mood: Optional[str] = None
    energy: Optional[float] = None  # 0-1
    acousticness: Optional[float] = None  # 0-1
    vibe: str = ""  # free-text description
    liked: List[str] = field(default_factory=list)  # song titles
    skipped: List[str] = field(default_factory=list)  # song titles

    def __post_init__(self) -> None:
        self.genre = (self.genre or "").strip() or None
        self.mood = (self.mood or "").strip() or None
        self.vibe = (self.vibe or "").strip()
        for name in ("energy", "acousticness"):
            value = getattr(self, name)
            if value is not None and not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1, got {value}")


@dataclass
class Recommendation:
    song: Song
    score: float  # 0-1, used for ranking
    content_score: Optional[float]  # None if no structured preference was given
    semantic_score: Optional[float]  # None if semantic retrieval did not run
    confidence: float  # 0-1 heuristic, not a probability
    reasons: List[str]

    @property
    def confidence_label(self) -> str:
        if self.confidence >= 0.70:
            return "High"
        if self.confidence >= 0.45:
            return "Medium"
        return "Low"
