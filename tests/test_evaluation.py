import pytest

from conftest import make_song
from melodai import RecommendationPipeline, evaluation


def test_precision_and_ndcg_reward_relevant_songs_ranked_high():
    assert evaluation.precision_at_k([True, False, True, False], 4) == 0.5
    assert evaluation.ndcg_at_k([True, False], 1, 2) == 1.0
    assert evaluation.ndcg_at_k([False, True], 1, 2) < 1.0
    assert evaluation.ndcg_at_k([False, False], 0, 2) == 0.0


def test_relevance_rules():
    song = make_song(1, genre="jazz", energy=0.3)
    assert evaluation.is_relevant(song, {"genre": ["jazz"], "energy_max": 0.5})
    assert not evaluation.is_relevant(song, {"genre": ["rock"]})
    assert not evaluation.is_relevant(song, {"energy_min": 0.5})


def test_rating_sheet_round_trip(tmp_path, songs):
    path = tmp_path / "ratings.csv"
    queries = {"free_text": [{"query": "pop", "relevant": {}}]}
    evaluation.export_rating_sheet(RecommendationPipeline(songs), queries, path, k=2)
    with pytest.raises(ValueError, match="no rows"):
        evaluation.score_rating_sheet(path)
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    path.write_text("\n".join([lines[0], lines[1] + "y", lines[2] + "n"]), encoding="utf-8")
    assert evaluation.score_rating_sheet(path) == {"precision": 0.5, "requests": 1, "ratings": 2}


@pytest.fixture(scope="module")
def report():
    """End to end on the real catalog and embedding model."""
    return evaluation.evaluate(
        RecommendationPipeline.from_files(),
        RecommendationPipeline.from_files(semantic=False),
        evaluation.load_queries(),
    )


def test_free_text_quality_stays_well_above_baselines(report):
    free = report["free_text"]
    # Floors sit below the measured 0.45, to catch regressions rather than noise.
    assert free["hybrid"]["precision"] >= 0.35
    assert free["hybrid"]["precision"] >= 2 * free["popularity"]["precision"]
    assert free["hybrid"]["precision"] >= 2 * free["random"]["precision"]


def test_structured_requests_return_what_was_asked_for(report):
    assert report["structured"]["hybrid"]["precision"] >= 0.9
