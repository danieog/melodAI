"""Semantic retrieval over songs and knowledge documents (ChromaDB)."""
import uuid
from functools import lru_cache
from typing import Dict, Iterable, List, Tuple

import numpy as np

from .models import Song, UserProfile

MODEL_NAME = "all-MiniLM-L6-v2"
# The defaults of this approximate index missed a few true neighbours. The
# catalog is small, so search more widely.
INDEX_SETTINGS = {
    "hnsw:space": "cosine",
    "hnsw:M": 48,
    "hnsw:construction_ef": 400,
    "hnsw:search_ef": 400,
}


def _level(value: float, low: str, middle: str, high: str) -> str:
    if value < 0.4:
        return low
    return high if value > 0.7 else middle


def song_to_text(song: Song) -> str:
    tags = song.mood_tags.replace("|", ", ")
    return (
        f"{song.title} by {song.artist}. Genre: {song.genre}. Mood: {song.mood}. "
        f"Tags: {tags}. {_level(song.energy, 'Calm', 'Moderate', 'High')} energy, "
        f"{_level(song.acousticness, 'electronic', 'mixed', 'acoustic')} sound."
    )


def profile_to_query(profile: UserProfile) -> str:
    """Describe the profile in words. Empty string if there is nothing to say."""
    parts = []
    if profile.vibe:
        parts.append(profile.vibe)
    if profile.genre:
        parts.append(f"{profile.genre} music")
    if profile.mood:
        parts.append(f"{profile.mood} mood")
    if profile.energy is not None:
        parts.append(f"{_level(profile.energy, 'calm', 'moderate', 'high')} energy")
    if profile.acousticness is not None:
        parts.append(f"{_level(profile.acousticness, 'electronic', 'mixed', 'acoustic')} sound")
    if profile.liked:
        parts.append(f"similar to {', '.join(profile.liked)}")
    return ". ".join(parts)


class RetrievalUnavailable(RuntimeError):
    """A remote retrieval service could not be reached."""


class SemanticRetriever:
    """Embeds text and searches it. Pass `embedder` to replace the model."""

    def __init__(self, embedder=None, client=None):
        if embedder is None:
            from sentence_transformers import SentenceTransformer

            embedder = SentenceTransformer(MODEL_NAME)
        if client is None:
            import chromadb

            client = chromadb.Client()
        self.embedder = embedder
        self.client = client
        self._songs = None
        self._docs = None
        # One request searches songs and documents with the same query.
        self._embed_query = lru_cache(maxsize=256)(lambda query: self._embed([query])[0])

    def _embed(self, texts: List[str]) -> List[List[float]]:
        return np.asarray(self.embedder.encode(texts), dtype=float).tolist()

    def _create(self, kind: str, ids: List[str], texts: List[str]):
        if not texts:
            return None
        # A unique name keeps retrievers that share a client from colliding.
        collection = self.client.create_collection(
            f"{kind}-{uuid.uuid4().hex}",
            metadata=INDEX_SETTINGS,
            embedding_function=None,
        )
        collection.add(ids=ids, documents=texts, embeddings=self._embed(texts))
        return collection

    def index_songs(self, songs: List[Song]) -> None:
        self._songs = self._create(
            "songs", [str(s.id) for s in songs], [song_to_text(s) for s in songs]
        )

    def index_docs(self, docs: List[Dict]) -> None:
        self._docs = self._create(
            "docs", [d["id"] for d in docs], [d["content"] for d in docs]
        )

    def search_songs(self, query: str, n: int) -> Dict[int, float]:
        """Return {song id: cosine similarity} for the n closest songs."""
        if self._songs is None or not query.strip() or n <= 0:
            return {}
        found = self._songs.query(
            query_embeddings=[self._embed_query(query)],
            n_results=min(n, self._songs.count()),
            include=["distances"],
        )
        return {
            int(song_id): 1.0 - distance
            for song_id, distance in zip(found["ids"][0], found["distances"][0])
        }

    def similarities(self, query: str, song_ids: Iterable[int]) -> Dict[int, float]:
        """Cosine similarity for specific songs, whether or not they were retrieved."""
        ids = [str(i) for i in song_ids]
        if self._songs is None or not query.strip() or not ids:
            return {}
        stored = self._songs.get(ids=ids, include=["embeddings"])
        matrix = np.asarray(stored["embeddings"], dtype=float)
        vector = np.asarray(self._embed_query(query))
        norms = np.linalg.norm(matrix, axis=1) * np.linalg.norm(vector)
        values = matrix @ vector / np.where(norms == 0, 1.0, norms)
        return {int(i): float(v) for i, v in zip(stored["ids"], values)}

    def retrieve(
        self, query: str, n: int, candidate_ids: Iterable[int] = (), n_docs: int = 2
    ) -> Tuple[Dict[int, float], Dict[int, float], List[str]]:
        """Everything ranking needs, in one call (one round trip when remote).

        Returns the n closest songs, similarities for those and for the given
        candidates, and the closest knowledge documents.
        """
        hits = self.search_songs(query, n)
        ids = list(dict.fromkeys([*candidate_ids, *hits]))
        return hits, self.similarities(query, ids), self.search_docs(query, n_docs)

    def search_docs(self, query: str, n: int = 2) -> List[str]:
        if self._docs is None or not query.strip() or n <= 0:
            return []
        found = self._docs.query(
            query_embeddings=[self._embed_query(query)],
            n_results=min(n, self._docs.count()),
        )
        return found["documents"][0]
