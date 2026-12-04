"""The split services must behave like the single-process pipeline."""
import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import WordHashEmbedder
from melodai import RecommendationPipeline, UserProfile
from melodai.generation import Explainer
from melodai.retrieval import RetrievalUnavailable, SemanticRetriever
from melodai.services import ranking_api, retrieval_api
from melodai.services.remote import RemotePipeline, RemoteRetriever


@pytest.fixture
def retrieval_client(songs, docs):
    retriever = SemanticRetriever(embedder=WordHashEmbedder())
    return TestClient(retrieval_api.create_app(retriever, songs, docs))


def route_to(client, down=()):
    """A stand-in for httpx.post that sends requests to an in-process app."""
    calls = []

    def post(url, json, timeout):
        calls.append(url)
        if any(url.startswith(host) for host in down):
            raise httpx.ConnectError("replica down")
        response = client.post("/retrieve", json=json)
        response.request = httpx.Request("POST", url)
        return response

    post.calls = calls
    return post


def remote_pipeline(songs, docs, post, urls):
    return RecommendationPipeline(songs, docs, RemoteRetriever(urls, post=post), Explainer())


def test_split_services_give_the_same_results_as_one_process(
    songs, docs, retriever, retrieval_client, pop_fan
):
    local = RecommendationPipeline(songs, docs, retriever, Explainer())
    ranking = TestClient(ranking_api.create_app(
        remote_pipeline(songs, docs, route_to(retrieval_client), ["http://a"])
    ))
    split = RemotePipeline("http://unused", client=ranking)
    expected = local.recommend(pop_fan)
    actual = split.recommend(pop_fan)
    assert [r.song for r in actual.recommendations] == [r.song for r in expected.recommendations]
    assert [r.confidence for r in actual.recommendations] == pytest.approx(
        [r.confidence for r in expected.recommendations], abs=1e-4
    )
    assert actual.context_docs == expected.context_docs
    assert actual.warning is None


def test_requests_are_spread_across_replicas(songs, docs, retrieval_client, pop_fan):
    post = route_to(retrieval_client)
    pipe = remote_pipeline(songs, docs, post, ["http://a", "http://b"])
    for _ in range(4):
        pipe.recommend(pop_fan)
    assert [u.split("/")[2] for u in post.calls] == ["a", "b", "a", "b"]


def test_a_dead_replica_is_skipped(songs, docs, retrieval_client, pop_fan):
    post = route_to(retrieval_client, down=["http://a"])
    result = remote_pipeline(songs, docs, post, ["http://a", "http://b"]).recommend(pop_fan)
    assert result.warning is None and result.context_docs


def test_ranking_still_answers_when_retrieval_is_down(songs, docs, retrieval_client, pop_fan):
    post = route_to(retrieval_client, down=["http://a"])
    result = remote_pipeline(songs, docs, post, ["http://a"]).recommend(pop_fan)
    assert result.recommendations[0].song.title == "Pop Sunshine"
    assert result.recommendations[0].semantic_score is None
    assert "unavailable" in result.warning


def test_retriever_reports_failure_and_needs_a_url(retrieval_client):
    broken = RemoteRetriever(["http://a"], post=route_to(retrieval_client, down=["http://a"]))
    with pytest.raises(RetrievalUnavailable):
        broken.retrieve("pop", 3)
    with pytest.raises(ValueError):
        RemoteRetriever(["  "])


@pytest.mark.parametrize("body", [
    {"profile": {"energy": 7}},
    {"profile": {}, "k": 5000},
    {"profile": {"vibe": "x" * 501}},
    {"profile": {}, "strategy": "loudest"},
])
def test_ranking_api_rejects_bad_requests(songs, body):
    client = TestClient(ranking_api.create_app(
        RecommendationPipeline(songs, explainer=Explainer())
    ))
    assert client.post("/recommend", json=body).status_code == 422


def test_ranking_ignores_songs_it_does_not_know_about(songs, docs):
    class NewerCatalog:
        def index_songs(self, songs):
            pass

        def index_docs(self, docs):
            pass

        def retrieve(self, query, n, candidate_ids=(), n_docs=2):
            return {999: 0.9}, {999: 0.9}, []

    pipeline = RecommendationPipeline(songs, docs, NewerCatalog(), Explainer())
    result = pipeline.recommend(UserProfile(vibe="anything"))
    assert result.recommendations and result.semantic_hits == []
