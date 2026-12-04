"""Shared fixtures. Most tests use a tiny fake embedder so they are fast and exact."""
import re
import zlib
from unittest.mock import MagicMock

import numpy as np
import pytest

from melodai import Song, UserProfile
from melodai.generation import Explainer
from melodai.retrieval import SemanticRetriever


class WordHashEmbedder:
    """Bag-of-words vectors: texts that share words come out similar."""

    def encode(self, texts):
        vectors = np.zeros((len(texts), 256))
        for row, text in enumerate(texts):
            for word in re.findall(r"\w+", text.lower()):
                vectors[row, zlib.crc32(word.encode()) % 256] += 1
        return vectors


def make_song(song_id, **overrides) -> Song:
    fields = dict(
        id=song_id, title=f"Song {song_id}", artist=f"Artist {song_id}",
        genre="pop", mood="happy", energy=0.5, acousticness=0.5,
    )
    fields.update(overrides)
    return Song(**fields)


def fake_llm(text="A lovely set of songs."):
    client = MagicMock()
    client.chat.completions.create.return_value = MagicMock(
        choices=[MagicMock(message=MagicMock(content=text))]
    )
    return client


@pytest.fixture(autouse=True)
def no_real_api_key(request, monkeypatch):
    """Keep ordinary tests offline even if a key is configured."""
    if "live" not in request.keywords:
        monkeypatch.delenv("GROQ_API_KEY", raising=False)


@pytest.fixture
def songs():
    return [
        make_song(1, title="Pop Sunshine", genre="pop", mood="happy",
                  energy=0.8, acousticness=0.2, mood_tags="summer|upbeat"),
        make_song(2, title="Lofi Rain", genre="lofi", mood="chill",
                  energy=0.3, acousticness=0.9, mood_tags="rain|study"),
        make_song(3, title="Rock Thunder", genre="rock", mood="intense",
                  energy=0.95, acousticness=0.05, mood_tags="loud|driving"),
        make_song(4, title="Jazz Evenings", genre="jazz", mood="chill",
                  energy=0.4, acousticness=0.7, mood_tags="smooth|night"),
    ]


@pytest.fixture
def docs():
    return [
        {"id": "genre_pop", "content": "Pop music has catchy hooks and a happy sound."},
        {"id": "mood_chill", "content": "Chill music is calm, for rain and study."},
    ]


@pytest.fixture
def retriever():
    return SemanticRetriever(embedder=WordHashEmbedder())


@pytest.fixture
def pop_fan():
    return UserProfile(genre="pop", mood="happy", energy=0.8, acousticness=0.2)


@pytest.fixture
def offline_explainer():
    return Explainer()
