"""The command-line tool, the web launcher and how each service starts up."""
import runpy
import sys
from pathlib import Path

import dotenv
import pytest
import uvicorn
from fastapi.testclient import TestClient

import app as web_launcher
import main as cli
from conftest import WordHashEmbedder, fake_llm
from melodai import RecommendationPipeline
from melodai.generation import Explainer
from melodai.pipeline import Result
from melodai.retrieval import SemanticRetriever
from melodai.services import ranking_api, retrieval_api, web
from melodai.services.remote import RemoteRetriever

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def ignore_dotenv(monkeypatch):
    """A developer's .env must not turn these into real API calls."""
    for module in (cli, web_launcher, ranking_api):
        monkeypatch.setattr(module, "load_dotenv", lambda *a, **k: None)


def use_pipeline(monkeypatch, pipeline):
    monkeypatch.setattr(
        cli.RecommendationPipeline, "from_files", classmethod(lambda cls, **k: pipeline)
    )


def test_cli_prints_ranked_songs_with_confidence(monkeypatch, capsys, songs):
    use_pipeline(monkeypatch, RecommendationPipeline(songs, explainer=Explainer()))
    cli.main(["--genre", "jazz", "--energy", "4", "-k", "2"])
    out = capsys.readouterr().out
    assert "Top 2 of 4 songs" in out
    assert " 1. Jazz Evenings" in out and "confidence" in out


def test_cli_prints_the_ai_explanation(monkeypatch, capsys, songs):
    explainer = Explainer(client=fake_llm("Because it swings."))
    use_pipeline(monkeypatch, RecommendationPipeline(songs, explainer=explainer))
    cli.main(["--genre", "jazz"])
    assert "AI explanation:\nBecause it swings." in capsys.readouterr().out


def test_cli_reports_warnings_and_explanation_errors(monkeypatch, capsys):
    class Troubled:
        songs = []

        def recommend(self, *args, **kwargs):
            return Result(warning="Search is down.", error="quota exceeded")

    use_pipeline(monkeypatch, Troubled())
    cli.main([])
    out = capsys.readouterr().out
    assert "Search is down." in out and "AI explanation unavailable: quota exceeded" in out


def test_cli_rejects_values_outside_the_ten_point_scale():
    with pytest.raises(SystemExit):
        cli.parse_args(["--energy", "11"])


def test_web_launcher_listens_where_it_is_told(monkeypatch):
    started = {}
    monkeypatch.setattr(web_launcher, "create_app", lambda: "the app")
    monkeypatch.setattr(web_launcher.uvicorn, "run", lambda app, **k: started.update(k, app=app))
    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.setenv("PORT", "9000")
    web_launcher.main()
    assert started == {"app": "the app", "host": "0.0.0.0", "port": 9000}


def test_web_launcher_runs_as_a_script(monkeypatch):
    started = []
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(web, "create_app", lambda: "the app")
    monkeypatch.setattr(uvicorn, "run", lambda app, **k: started.append(app))
    runpy.run_path(str(ROOT / "src" / "app.py"), run_name="__main__")
    assert started == ["the app"]


@pytest.mark.parametrize("script", [
    "src/main.py", "scripts/build_catalog.py", "scripts/evaluate.py",
    "scripts/load_test.py", "scripts/load_test_docker.py", "src/melodai/ingest.py",
])
def test_every_script_has_help(script, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [script, "--help"])
    with pytest.raises(SystemExit) as stop:
        if script.endswith("ingest.py"):  # a module, run with python -m
            sys.modules.pop("melodai.ingest", None)
            runpy.run_module("melodai.ingest", run_name="__main__")
        else:
            runpy.run_path(str(ROOT / script), run_name="__main__")
    assert stop.value.code == 0
    assert "usage:" in capsys.readouterr().out


@pytest.mark.parametrize("urls, remote", [("", False), ("http://a,http://b", True)])
def test_ranking_service_starts_from_its_environment(monkeypatch, urls, remote):
    monkeypatch.setenv("MELODAI_RETRIEVAL_URLS", urls)
    built = []
    real = ranking_api.RecommendationPipeline

    def spy(songs, docs, retriever):
        built.append(retriever)
        return real(songs, docs, None, Explainer())

    monkeypatch.setattr(ranking_api, "RecommendationPipeline", spy)
    health = TestClient(ranking_api.create_app()).get("/health").json()
    assert health["songs"] > 1000 and health["catalog"]
    assert isinstance(built[0], RemoteRetriever) is remote


def test_retrieval_service_starts_from_the_catalog(monkeypatch):
    import torch

    threads = []
    monkeypatch.setattr(torch, "set_num_threads", threads.append)
    monkeypatch.setenv("MELODAI_TORCH_THREADS", "2")
    monkeypatch.setattr(
        retrieval_api, "SemanticRetriever",
        lambda: SemanticRetriever(embedder=WordHashEmbedder()),
    )
    health = TestClient(retrieval_api.create_app()).get("/health").json()
    assert health["songs"] > 1000 and health["docs"] > 0 and health["catalog"]
    assert threads == [2]


def test_web_service_uses_a_remote_ranker_when_given_one(monkeypatch, songs):
    pipeline = RecommendationPipeline(songs, explainer=Explainer())
    asked = []
    monkeypatch.setattr(web, "RemotePipeline", lambda url: asked.append(url) or pipeline)
    monkeypatch.setenv("MELODAI_API_URL", "http://ranking:8000")
    assert TestClient(web.create_app()).get("/health").json()["songs"] == 4
    assert asked == ["http://ranking:8000"]


def test_web_service_ranks_in_process_otherwise(monkeypatch, songs):
    pipeline = RecommendationPipeline(songs, explainer=Explainer())
    monkeypatch.delenv("MELODAI_API_URL", raising=False)
    monkeypatch.setattr(web.RecommendationPipeline, "from_files", classmethod(lambda cls: pipeline))
    assert TestClient(web.create_app()).get("/health").json()["songs"] == 4
