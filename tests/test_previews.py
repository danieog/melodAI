"""Song previews. Apple is replaced with a stand-in."""
import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import make_song
from melodai import RecommendationPipeline
from melodai.generation import Explainer
from melodai.services import web
from melodai.services.previews import PreviewFinder

SONG = make_song(1, title="Take Five - Remastered", artist="The Dave Brubeck Quartet, Guest")


def item(**changes):
    return {"trackName": "Take Five", "artistName": "Dave Brubeck Quartet",
            "previewUrl": "https://audio-ssl.itunes.apple.com/a.m4a",
            "trackViewUrl": "https://music.apple.com/us/album/1", **changes}


def finder(*results, status=200, calls=None):
    def answer(request):
        if calls is not None:
            calls.append(request.url)
        return httpx.Response(status, json={"results": list(results)})

    return PreviewFinder(httpx.Client(transport=httpx.MockTransport(answer)))


def test_finds_the_same_song_and_asks_apple_only_once():
    calls = []
    found = finder(item(), calls=calls)
    assert found.find(SONG) == found.find(SONG)
    assert found.find(SONG)["url"].endswith("a.m4a")
    assert len(calls) == 1
    assert calls[0].params["term"] == "Take Five - Remastered The Dave Brubeck Quartet"


@pytest.mark.parametrize("changes", [
    {"trackName": "Blue Rondo"},
    {"artistName": "Cover Band"},
    {"artistName": ""},
    {"previewUrl": ""},
    {"previewUrl": "https://example.com/a.m4a"},
    {"trackViewUrl": "http://music.apple.com/x"},
])
def test_rejects_other_songs_and_other_hosts(changes):
    assert finder(item(**changes)).find(SONG) is None


def client(previews, songs):
    pipeline = RecommendationPipeline(songs, explainer=Explainer())
    return TestClient(web.create_app(pipeline, previews=previews))


def test_the_web_service_serves_previews(songs):
    page = client(finder(item(trackName="Pop Sunshine", artistName="Artist 1")), songs)
    assert page.get("/preview/1").json()["link"].startswith("https://music.apple.com")
    assert page.get("/preview/2").json() == {"url": None, "link": None}
    assert page.get("/preview/999").status_code == 404


def test_apple_being_down_is_reported(songs):
    assert client(finder(status=500), songs).get("/preview/1").status_code == 503


def test_the_page_may_play_apple_audio_and_is_never_served_stale(songs):
    headers = client(finder(), songs).get("/app.js").headers
    assert "media-src https://*.itunes.apple.com" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-cache"


def test_retries_without_the_suffix_before_giving_up():
    calls = []
    assert finder(calls=calls).find(SONG) is None
    assert [url.params["term"] for url in calls] == [
        "Take Five - Remastered The Dave Brubeck Quartet",
        "Take Five The Dave Brubeck Quartet",
    ]


@pytest.mark.parametrize("title, artist, found", [
    ("99 Problems", "Jay-Z", {"trackName": "99 Problems", "artistName": "JAŸ-Z"}),
    ("Uptown Funk", "Bruno Mars",
     {"trackName": "Uptown Funk (feat. Bruno Mars)", "artistName": "Mark Ronson"}),
])
def test_matches_accented_and_featured_artists(title, artist, found):
    assert finder(item(**found)).find(make_song(1, title=title, artist=artist))


def test_japanese_voiced_marks_are_not_accents():
    song = make_song(1, title="か", artist="Ado")
    assert finder(item(trackName="が", artistName="Ado")).find(song) is None


def test_japanese_songs_are_also_looked_up_in_japans_store():
    calls = []
    song = make_song(1, title="怪物", artist="YOASOBI", genre="J-pop")
    assert finder(calls=calls).find(song) is None
    assert [url.params["country"] for url in calls] == ["US", "JP"]
