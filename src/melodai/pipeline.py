"""Connects ingestion, retrieval, ranking and generation."""
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import ingestion, ranking
from .generation import Explainer
from .models import Recommendation, Song, UserProfile
from .retrieval import RetrievalUnavailable, SemanticRetriever, profile_to_query

CANDIDATES_PER_SOURCE = 50
logger = logging.getLogger(__name__)


@dataclass
class Result:
    recommendations: List[Recommendation] = field(default_factory=list)
    context_docs: List[str] = field(default_factory=list)
    semantic_hits: List[Song] = field(default_factory=list)
    explanation: str = ""
    explanation_source: str = "none"
    error: Optional[str] = None
    warning: Optional[str] = None  # set when retrieval was skipped


class RecommendationPipeline:
    """With no retriever, ranking is content-based only."""

    def __init__(
        self,
        songs: List[Song],
        docs: Optional[List[Dict]] = None,
        retriever: Optional[SemanticRetriever] = None,
        explainer: Optional[Explainer] = None,
    ):
        self.songs = list(songs)
        self.docs = list(docs or [])
        self.retriever = retriever
        self.explainer = explainer or Explainer()
        self._by_id = {song.id: song for song in self.songs}
        if retriever is not None:
            retriever.index_songs(self.songs)
            retriever.index_docs(self.docs)

    @property
    def llm_available(self) -> bool:
        return self.explainer.client is not None

    @classmethod
    def from_files(cls, semantic: bool = True, **kwargs) -> "RecommendationPipeline":
        retriever = SemanticRetriever() if semantic else None
        return cls(*ingestion.load_catalog(), retriever, **kwargs)

    def recommend(
        self,
        profile: UserProfile,
        k: int = 5,
        strategy: str = "balanced",
        explain: bool = True,
    ) -> Result:
        if strategy not in ranking.STRATEGIES:
            raise ValueError(f"unknown strategy: {strategy}")
        if k <= 0 or not self.songs:
            return Result()

        query = profile_to_query(profile)
        pool = max(CANDIDATES_PER_SOURCE, k * 5)

        # Candidate set: best content matches plus best semantic matches.
        by_content = sorted(
            self.songs,
            key=lambda s: (
                -(ranking.content_score(profile, s, strategy)[0] or 0.0),
                -s.popularity,
                s.id,
            ),
        )
        candidate_ids = [song.id for song in by_content[:pool]]

        hits: Dict[int, float] = {}
        similarity: Dict[int, float] = {}
        docs: List[str] = []
        warning = None
        if self.retriever is not None and query:
            try:
                hits, similarity, docs = self.retriever.retrieve(query, pool, candidate_ids)
                # A retrieval service may hold a newer catalog than this one.
                hits = {i: v for i, v in hits.items() if i in self._by_id}
                candidate_ids = list(dict.fromkeys([*candidate_ids, *hits]))
            except RetrievalUnavailable as exc:
                logger.error("Retrieval unavailable: %s", exc)
                warning = "Semantic search is unavailable, so only your settings were used."

        ranked = sorted(
            (
                ranking.score_candidate(
                    profile, self._by_id[song_id], similarity.get(song_id), strategy
                )
                for song_id in candidate_ids
            ),
            key=ranking.sort_key,
        )
        # Capping genres would work against a user who asked for one.
        top = ranking.diversity_rerank(ranked, k, max_per_genre=None if profile.genre else 3)

        result = Result(
            recommendations=top,
            context_docs=docs,
            warning=warning,
            semantic_hits=[self._by_id[i] for i in sorted(hits, key=hits.get, reverse=True)[:5]],
        )
        if explain:
            result.explanation, result.explanation_source, result.error = (
                self.explainer.explain(profile, top, docs)
            )
        return result
