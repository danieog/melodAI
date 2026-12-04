from unittest.mock import MagicMock

import pytest

from conftest import fake_llm, make_song
from melodai import RecommendationPipeline, UserProfile
from melodai.generation import Explainer, build_prompt


@pytest.fixture
def pipeline(songs, docs, retriever, offline_explainer):
    return RecommendationPipeline(songs, docs, retriever, offline_explainer)


def titles(result):
    return [r.song.title for r in result.recommendations]


def test_end_to_end_returns_ranked_explained_confident_results(pipeline, pop_fan):
    result = pipeline.recommend(pop_fan, k=3)
    assert titles(result)[0] == "Pop Sunshine"
    assert all(0 <= r.confidence <= 1 and r.reasons for r in result.recommendations)
    assert result.context_docs and result.semantic_hits
    assert result.explanation_source == "template"
    assert "Pop Sunshine" in result.explanation


def test_hybrid_blends_both_signals(pipeline, pop_fan):
    rec = pipeline.recommend(pop_fan, k=1).recommendations[0]
    assert rec.content_score is not None and rec.semantic_score is not None
    assert rec.score == pytest.approx(0.7 * rec.content_score + 0.3 * rec.semantic_score)


def test_free_text_alone_drives_ranking(pipeline):
    result = pipeline.recommend(UserProfile(vibe="rain study"), k=1)
    assert titles(result) == ["Lofi Rain"]


def test_semantic_search_adds_candidates_content_scoring_misses(retriever, offline_explainer):
    # Distinct filler text: identical vectors would stall the approximate index.
    songs = [make_song(i, title=f"filler{i} word{i * 7}", popularity=90) for i in range(1, 101)]
    songs.append(make_song(500, title="Thunderstorm Lullaby", popularity=1))
    pipe = RecommendationPipeline(songs, retriever=retriever, explainer=offline_explainer)
    assert titles(pipe.recommend(UserProfile(vibe="thunderstorm lullaby"), k=1)) == [
        "Thunderstorm Lullaby"
    ]


def test_content_only_mode(songs, pop_fan, offline_explainer):
    pipe = RecommendationPipeline(songs, explainer=offline_explainer)
    result = pipe.recommend(pop_fan, k=2)
    assert titles(result)[0] == "Pop Sunshine"
    assert result.recommendations[0].semantic_score is None
    assert result.context_docs == []


# ── Sparse and ambiguous inputs ──────────────────────────────────────────────

def test_empty_profile_falls_back_to_popularity(retriever, offline_explainer):
    songs = [make_song(1, popularity=10), make_song(2, popularity=95)]
    pipe = RecommendationPipeline(songs, retriever=retriever, explainer=offline_explainer)
    result = pipe.recommend(UserProfile())
    assert [r.song.id for r in result.recommendations] == [2, 1]
    assert {r.confidence_label for r in result.recommendations} == {"Low"}
    assert result.semantic_hits == []


@pytest.mark.parametrize("profile", [
    UserProfile(genre="polka"),
    UserProfile(vibe="zxqv blorp"),
    UserProfile(genre="polka", mood="wistful", vibe="???"),
])
def test_unrecognised_input_still_answers_with_low_confidence(pipeline, profile):
    result = pipeline.recommend(profile, k=3)
    assert len(result.recommendations) == 3
    assert {r.confidence_label for r in result.recommendations} == {"Low"}


def test_empty_catalog(offline_explainer, retriever, pop_fan):
    pipe = RecommendationPipeline([], retriever=retriever, explainer=offline_explainer)
    result = pipe.recommend(pop_fan)
    assert (result.recommendations, result.explanation) == ([], "")


def test_k_larger_than_catalog(pipeline, pop_fan, songs):
    assert len(pipeline.recommend(pop_fan, k=50).recommendations) == len(songs)


def test_no_knowledge_documents(songs, retriever, offline_explainer, pop_fan):
    pipe = RecommendationPipeline(songs, [], retriever, offline_explainer)
    assert pipe.recommend(pop_fan).context_docs == []


def test_unknown_strategy_is_an_error(pipeline, pop_fan):
    with pytest.raises(ValueError):
        pipeline.recommend(pop_fan, strategy="loudest")


# ── Generation ───────────────────────────────────────────────────────────────

def test_llm_receives_songs_and_retrieved_context(songs, docs, retriever, pop_fan):
    client = fake_llm("Great picks.")
    pipe = RecommendationPipeline(songs, docs, retriever, Explainer(client))
    result = pipe.recommend(pop_fan)
    assert (result.explanation, result.explanation_source) == ("Great picks.", "llm")
    prompt = client.chat.completions.create.call_args.kwargs["messages"][0]["content"]
    assert "Pop Sunshine" in prompt
    assert "Music Knowledge Base" in prompt
    assert all(doc in prompt for doc in result.context_docs)


def test_prompt_without_context_never_mentions_a_knowledge_base(pipeline, pop_fan):
    recs = pipeline.recommend(pop_fan).recommendations
    assert "Knowledge Base" not in build_prompt(pop_fan, recs, [])


@pytest.mark.parametrize("client", [
    MagicMock(**{"chat.completions.create.side_effect": RuntimeError("API down")}),
    fake_llm(""),
    fake_llm(None),
])
def test_llm_failure_falls_back_to_template(client, songs, pop_fan):
    pipe = RecommendationPipeline(songs, explainer=Explainer(client))
    result = pipe.recommend(pop_fan)
    assert result.recommendations
    assert result.explanation_source == "template" and result.error
    assert "Pop Sunshine" in result.explanation


@pytest.mark.parametrize("key", ["", "your_key_here"])
def test_missing_or_placeholder_key_means_no_client(key, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", key)
    assert Explainer().client is None


@pytest.mark.live
def test_live_groq_explanation_names_a_recommended_song(songs, pop_fan):
    from dotenv import load_dotenv

    load_dotenv()
    explainer = Explainer()
    if explainer.client is None:
        pytest.skip("GROQ_API_KEY not set")
    result = RecommendationPipeline(songs, explainer=explainer).recommend(pop_fan)
    assert result.explanation_source == "llm", result.error
    assert any(title in result.explanation for title in titles(result))
