"""Less common paths through the package."""
import groq
import pytest

from melodai import UserProfile, evaluation
from melodai.generation import Explainer
from melodai.retrieval import profile_to_query
from melodai.services.remote import RemoteRetriever


def test_a_configured_key_creates_a_groq_client(monkeypatch):
    monkeypatch.setattr(groq, "Groq", lambda api_key: f"client for {api_key}")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    assert Explainer().client == "client for test-key"


def test_nothing_to_explain_without_recommendations():
    assert Explainer().explain(UserProfile(), [], []) == ("", "none", None)


def test_liked_songs_are_part_of_the_search_query():
    assert "similar to Take Five, So What" in profile_to_query(
        UserProfile(liked=["Take Five", "So What"]))


def test_an_unrated_sheet_is_an_error(tmp_path):
    sheet = tmp_path / "ratings.csv"
    sheet.write_text("request,rank,title,artist,relevant (y/n)\nq,1,t,a,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no rows"):
        evaluation.score_rating_sheet(sheet)


def test_remote_retriever_builds_its_own_client_and_ignores_local_indexing(songs, docs):
    retriever = RemoteRetriever([" http://a/ "])
    retriever.index_songs(songs)
    retriever.index_docs(docs)
    assert retriever.urls == ["http://a"] and callable(retriever._post)


def test_a_rating_other_than_y_or_n_is_an_error(tmp_path):
    sheet = tmp_path / "ratings.csv"
    sheet.write_text("request,rank,title,artist,relevant (y/n)\nq,1,t,a,maybe\n", encoding="utf-8")
    with pytest.raises(ValueError, match="must be y or n"):
        evaluation.score_rating_sheet(sheet)
