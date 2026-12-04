"""The record player page and the API behind it."""
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from melodai import RecommendationPipeline
from melodai.generation import Explainer
from melodai.services import web

EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF]")


@pytest.fixture
def client(songs):
    return TestClient(web.create_app(RecommendationPipeline(songs, explainer=Explainer())))


@pytest.mark.parametrize("path", ["/", "/styles.css", "/app.js"])
def test_page_files_are_served_with_a_strict_policy_and_no_emojis(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert not EMOJI.search(response.text)


def test_page_has_no_inline_styles(client):
    # The content security policy would silently block them.
    assert "style=" not in client.get("/").text


def test_options_list_the_catalog(client):
    data = client.get("/options").json()
    assert data["genres"] == ["jazz", "lofi", "pop", "rock"]
    assert data["llm"] is False


def test_recommend_answers_the_page(client):
    response = client.post("/recommend", json={"profile": {"genre": "jazz"}, "k": 10})
    assert response.json()["recommendations"][0]["song"]["title"] == "Jazz Evenings"


def test_unreachable_ranking_service_gives_502(songs):
    class Down(RecommendationPipeline):
        def recommend(self, *args, **kwargs):
            raise httpx.ConnectError("down")

    client = TestClient(web.create_app(Down(songs, explainer=Explainer())))
    assert client.post("/recommend", json={"profile": {}}).status_code == 502
