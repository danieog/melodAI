"""The scripts. Server processes and Docker are replaced with stand-ins."""
import csv
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest

import build_catalog
import evaluate
import load_test
import load_test_docker as docker_load
from melodai import RecommendationPipeline
from melodai.generation import Explainer

# --- catalog builder ---------------------------------------------------------


@pytest.mark.parametrize("valence, energy, danceability, mood", [
    (0.7, 0.8, 0.5, "energetic"), (0.4, 0.8, 0.7, "confident"), (0.2, 0.8, 0.5, "intense"),
    (0.2, 0.5, 0.5, "sad"), (0.5, 0.4, 0.5, "chill"), (0.35, 0.4, 0.5, "sad"),
    (0.7, 0.6, 0.5, "happy"), (0.5, 0.6, 0.5, "uplifting"), (0.4, 0.6, 0.5, "moody"),
])
def test_moods_are_derived_from_audio_features(valence, energy, danceability, mood):
    assert build_catalog.derive_mood(valence, energy, danceability) == mood


@pytest.mark.parametrize("features, tags", [
    ((0.8, 0.8, 0.9, 0.8, 0.7), "danceable|acoustic|high-energy|bright|instrumental"),
    ((0.1, 0.1, 0.2, 0.2, 0.0), "mellow|dark"),
])
def test_tags_are_derived_from_audio_features(features, tags):
    names = ("danceability", "acousticness", "energy", "valence", "instrumentalness")
    assert build_catalog.derive_tags(SimpleNamespace(**dict(zip(names, features)))) == tags


def track(name, artist, track_id, popularity=50, genre="pop", duration=200_000):
    return {
        "track_id": track_id, "track_name": name, "artists": artist, "track_genre": genre,
        "popularity": popularity, "duration_ms": duration, "speechiness": 0.1, "tempo": 120,
        "valence": 0.7, "energy": 0.8, "danceability": 0.5, "acousticness": 0.2,
        "instrumentalness": 0.0, "explicit": False,
    }


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_builder_adds_new_songs_and_skips_repeats(tmp_path, monkeypatch):
    seed = {key: "" for key in (
        "id", "title", "artist", "genre", "mood", "energy", "tempo_bpm", "valence",
        "danceability", "acousticness", "popularity", "release_decade", "mood_tags",
        "explicit", "duration_sec", "youtube_url")}
    seed.update(id="7", title="Take Five", artist="The Dave Brubeck Quartet")
    write_csv(tmp_path / "seed_songs.csv", [seed])
    rows = [
        track("Take Five - Remastered", "Dave Brubeck Quartet", "a", 99),  # already seeded
        track("Too Short", "Someone", "b", 90, duration=1000),
        *[track(f"Hit {n}", "Busy Artist;Guest", f"c{n}", 80 - n) for n in range(6)],
    ]
    write_csv(tmp_path / "dataset.csv", rows)
    monkeypatch.setattr(build_catalog, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["build_catalog.py", str(tmp_path / "dataset.csv")])
    build_catalog.main()
    with open(tmp_path / "songs.csv", newline="", encoding="utf-8") as handle:
        built = list(csv.DictReader(handle))
    assert [s["title"] for s in built] == ["Take Five", "Hit 0", "Hit 1", "Hit 2", "Hit 3"]
    assert built[1]["id"] == "8" and built[1]["artist"] == "Busy Artist, Guest"
    assert built[1]["mood"] == "energetic"


def test_builder_stops_at_the_limit_for_each_genre(tmp_path, monkeypatch):
    write_csv(tmp_path / "seed_songs.csv", [{
        "id": "1", "title": "Seed", "artist": "A", "genre": "pop", "mood": "happy",
        "energy": "0.5", "tempo_bpm": "", "valence": "", "danceability": "",
        "acousticness": "0.5", "popularity": "", "release_decade": "", "mood_tags": "",
        "explicit": "", "duration_sec": "", "youtube_url": ""}])
    write_csv(tmp_path / "dataset.csv", [track(f"S{n}", f"Artist {n}", str(n)) for n in range(4)])
    monkeypatch.setattr(build_catalog, "DATA_DIR", tmp_path)
    monkeypatch.setattr(build_catalog, "PER_GENRE", 2)
    monkeypatch.setattr(sys, "argv", ["build_catalog.py", str(tmp_path / "dataset.csv")])
    build_catalog.main()
    assert len((tmp_path / "songs.csv").read_text(encoding="utf-8").splitlines()) == 4


def test_builder_leaves_out_songs_without_a_preview(tmp_path, monkeypatch):
    seed = {key: "" for key in ("id", "title", "artist")}
    seed.update(id="1", title="Silent Seed", artist="A")
    write_csv(tmp_path / "seed_songs.csv", [seed])
    write_csv(tmp_path / "no_preview.csv", [{"title": "Silent Seed", "artist": "A"}])
    monkeypatch.setattr(build_catalog, "DATA_DIR", tmp_path)
    monkeypatch.setattr(build_catalog, "GENRES", {})
    write_csv(tmp_path / "dataset.csv", [track("Unused", "B", "a")])
    monkeypatch.setattr(sys, "argv", ["build_catalog.py", str(tmp_path / "dataset.csv")])
    build_catalog.main()
    assert len((tmp_path / "songs.csv").read_text(encoding="utf-8").splitlines()) == 1


# --- quality evaluation ------------------------------------------------------


def run_evaluate(monkeypatch, songs, docs, retriever, *args):
    def from_files(cls, semantic=True):
        return RecommendationPipeline(songs, docs, retriever if semantic else None, Explainer())

    monkeypatch.setattr(evaluate.RecommendationPipeline, "from_files", classmethod(from_files))
    monkeypatch.setattr(sys, "argv", ["evaluate.py", *args])
    evaluate.main()


def test_evaluate_prints_metrics(monkeypatch, capsys, songs, docs, retriever):
    run_evaluate(monkeypatch, songs, docs, retriever)
    out = capsys.readouterr().out
    assert "free_text" in out and "structured" in out and "hybrid" in out


def test_evaluate_exports_a_sheet_and_scores_it(monkeypatch, capsys, tmp_path,
                                                songs, docs, retriever):
    sheet = tmp_path / "ratings.csv"
    run_evaluate(monkeypatch, songs, docs, retriever, "--export", str(sheet), "-k", "1")
    assert "Wrote" in capsys.readouterr().out
    lines = sheet.read_text(encoding="utf-8-sig").splitlines()
    sheet.write_text("\n".join([lines[0], *[line + "y" for line in lines[1:]]]),
                     encoding="utf-8-sig")
    run_evaluate(monkeypatch, songs, docs, retriever, "--score", str(sheet))
    assert "Human-rated precision: 1.00" in capsys.readouterr().out


# --- local load test ---------------------------------------------------------


class FakeProcess:
    def __init__(self, exited=None):
        self.exited, self.killed = exited, False

    def poll(self):
        return self.exited

    def kill(self):
        self.killed = True

    def wait(self):
        pass


def ok(url, **kwargs):
    return httpx.Response(200, request=httpx.Request("GET", url))


def test_replicas_are_started_with_limited_threads(monkeypatch):
    seen = {}
    monkeypatch.setattr(load_test.subprocess, "Popen", lambda cmd, **k: seen.update(k, cmd=cmd))
    load_test.start(8101)
    assert "8101" in seen["cmd"] and seen["env"]["OMP_NUM_THREADS"] == "2"


def test_waiting_for_a_service(monkeypatch):
    answers = iter([httpx.ConnectError("not yet"), None])

    def get(url, **kwargs):
        error = next(answers)
        if error:
            raise error
        return ok(url)

    monkeypatch.setattr(load_test.httpx, "get", get)
    monkeypatch.setattr(load_test.time, "sleep", lambda s: None)
    load_test.wait_until_ready("http://a", FakeProcess())
    with pytest.raises(RuntimeError, match="exited early"):
        load_test.wait_until_ready("http://a", FakeProcess(exited=1))
    with pytest.raises(RuntimeError, match="did not start"):
        load_test.wait_until_ready("http://a", FakeProcess(), timeout=0)


def test_load_counts_failures():
    class EveryOtherFails:
        calls = 0

        def retrieve(self, *args):
            self.calls += 1
            if self.calls % 2:
                raise RuntimeError("down")

    rate, p95, failed = load_test.run_load(EveryOtherFails(), 40, 1)
    assert failed == 20 and rate > 0 and p95 >= 0


def test_local_load_test_reports_each_size_and_stops_its_replicas(monkeypatch, capsys):
    processes = []
    monkeypatch.setattr(load_test, "start",
                        lambda port: processes.append(FakeProcess()) or processes[-1])
    monkeypatch.setattr(load_test, "wait_until_ready", lambda url, process: None)
    monkeypatch.setattr(load_test, "run_load", lambda *a: (50.0, 0.1, 0))
    monkeypatch.setattr(sys, "argv", ["load_test.py"])
    load_test.main()
    assert "0 of 100 requests failed" in capsys.readouterr().out
    assert len(processes) == 4 and all(p.killed for p in processes)


# --- Docker load test --------------------------------------------------------


def test_compose_returns_output_or_raises_without_passing_on_the_groq_key(monkeypatch):
    def run(command, env, **kwargs):
        assert env["GROQ_API_KEY"] == ""
        return subprocess.CompletedProcess(command, int("bad" in command), "out", "broken")

    monkeypatch.setattr(docker_load.subprocess, "run", run)
    assert docker_load.compose("ps") == "out"
    with pytest.raises(RuntimeError, match="broken"):
        docker_load.compose("bad")


def test_scaling_retries_once(monkeypatch):
    calls = []

    def compose(*args):
        calls.append(args)
        if len(calls) == 1:
            raise RuntimeError("API error")

    monkeypatch.setattr(docker_load, "compose", compose)
    monkeypatch.setattr(docker_load.time, "sleep", lambda s: None)
    docker_load.scale({"web": 2})
    assert len(calls) == 2 and "web=2" in calls[1]


def test_generator_marks_errors_and_searchless_answers_as_failures(monkeypatch):
    answers = iter([
        httpx.Response(200, json={"warning": None}),
        httpx.Response(200, json={"warning": "no search"}),
        httpx.Response(500),
    ])
    real = httpx.Client
    transport = httpx.MockTransport(lambda request: next(answers))
    monkeypatch.setattr(docker_load.httpx, "Client",
                        lambda **k: real(base_url="http://test", transport=transport))
    _, _, times = docker_load.drive(["q"], 3, 1, True)
    assert [t is None for t in times] == [False, True, True]


def test_load_is_split_over_generators(monkeypatch):
    monkeypatch.setattr(docker_load, "drive",
                        lambda q, requests, c, s: (0.0, 2.0, [0.5] * (requests - 1) + [None]))
    with ThreadPoolExecutor(2) as pool:
        assert docker_load.run_load(pool, ["q"], 10, 4, True) == (4.0, 0.5, 2)


def test_requests_are_counted_per_replica(monkeypatch):
    log = ("web-1  | POST /recommend 200\nweb-2  | POST /recommend 200\n"
           "web-2  | POST /recommend 200\nweb-1  | GET /health 200\n")
    monkeypatch.setattr(docker_load, "compose", lambda *a: log)
    assert docker_load.requests_per_replica("web", "0") == [1, 2]


def test_docker_load_test_scales_one_service_at_a_time(monkeypatch, capsys):
    sizes = []
    monkeypatch.setattr(docker_load, "scale", sizes.append)
    monkeypatch.setattr(docker_load, "run_load", lambda *a: (10.0, 0.2, 0))
    monkeypatch.setattr(docker_load, "requests_per_replica", lambda *a: [1])
    monkeypatch.setattr(docker_load, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(docker_load.time, "sleep", lambda s: None)
    monkeypatch.setattr(sys, "argv", ["load_test_docker.py", "--tiers", "web"])
    docker_load.main()
    assert [s["web"] for s in sizes] == [1, 2, 4]
    assert all(s["ranking"] == 4 and s["retrieval"] == 4 for s in sizes)
    assert "scaling web" in capsys.readouterr().out
