"""Offline recommendation-quality metrics.

Free-text requests are judged against audio features and genre labels. That is
a proxy for relevance, not listener opinion. Human ratings can be scored too.
"""
import csv
import json
import math
import random
from pathlib import Path
from statistics import mean
from typing import Dict, List, Sequence

from .ingestion import DATA_DIR
from .models import Song, UserProfile
from .pipeline import RecommendationPipeline

QUERIES_PATH = DATA_DIR / "eval_queries.json"
RANDOM_TRIALS = 200


def is_relevant(song: Song, rules: Dict) -> bool:
    """True if the song satisfies every rule."""
    for rule, wanted in rules.items():
        if rule in ("genre", "mood"):
            if getattr(song, rule) not in wanted:
                return False
            continue
        name, bound = rule.rsplit("_", 1)
        value = getattr(song, name)
        if (bound == "min" and value < wanted) or (bound == "max" and value > wanted):
            return False
    return True


def precision_at_k(flags: Sequence[bool], k: int) -> float:
    return sum(flags[:k]) / k


def ndcg_at_k(flags: Sequence[bool], total_relevant: int, k: int) -> float:
    """Like precision, but relevant songs count more the higher they rank."""
    ideal = sum(1 / math.log2(i + 2) for i in range(min(k, total_relevant)))
    if ideal == 0:
        return 0.0
    return sum(1 / math.log2(i + 2) for i, hit in enumerate(flags[:k]) if hit) / ideal


def load_queries(path: Path = QUERIES_PATH) -> Dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _summarise(cases: List[Dict], songs: List[Song], rank, k: int) -> Dict[str, float]:
    """Average the metrics over cases. `rank(case)` returns songs, best first."""
    precisions, ndcgs = [], []
    for case in cases:
        total = sum(is_relevant(s, case["relevant"]) for s in songs)
        flags = [is_relevant(s, case["relevant"]) for s in rank(case)]
        precisions.append(precision_at_k(flags, k))
        ndcgs.append(ndcg_at_k(flags, total, k))
    return {"precision": mean(precisions), "ndcg": mean(ndcgs)}


def _baselines(cases: List[Dict], songs: List[Song], k: int) -> Dict[str, Dict[str, float]]:
    popular = sorted(songs, key=lambda s: (-s.popularity, s.id))[:k]
    rng = random.Random(0)
    trials = [
        _summarise(cases, songs, lambda _: rng.sample(songs, min(k, len(songs))), k)
        for _ in range(RANDOM_TRIALS)
    ]
    return {
        "popularity": _summarise(cases, songs, lambda _: popular, k),
        "random": {name: mean(t[name] for t in trials) for name in ("precision", "ndcg")},
    }


def _recommend(pipeline: RecommendationPipeline, profile: UserProfile, k: int) -> List[Song]:
    return [r.song for r in pipeline.recommend(profile, k=k, explain=False).recommendations]


def evaluate(
    pipeline: RecommendationPipeline,
    content_only: RecommendationPipeline,
    queries: Dict,
    k: int = 5,
) -> Dict[str, Dict[str, Dict[str, float]]]:
    songs = pipeline.songs
    free = queries["free_text"]
    # For structured profiles "relevant" is the requested genre and mood. The
    # content score uses those directly, so this only catches regressions.
    structured = [
        {
            "profile": case["profile"],
            "relevant": {n: [case["profile"][n]] for n in ("genre", "mood")},
        }
        for case in queries["structured"]
    ]
    return {
        "free_text": {
            "hybrid": _summarise(
                free, songs,
                lambda c: _recommend(pipeline, UserProfile(vibe=c["query"]), k), k,
            ),
            **_baselines(free, songs, k),
        },
        "structured": {
            "hybrid": _summarise(
                structured, songs,
                lambda c: _recommend(pipeline, UserProfile(**c["profile"]), k), k,
            ),
            "content_only": _summarise(
                structured, songs,
                lambda c: _recommend(content_only, UserProfile(**c["profile"]), k), k,
            ),
            **_baselines(structured, songs, k),
        },
    }


# ── Human ratings ────────────────────────────────────────────────────────────

def export_rating_sheet(
    pipeline: RecommendationPipeline, queries: Dict, path: Path, k: int = 5
) -> None:
    """Write the top results for each free-text request, with a blank rating."""
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["request", "rank", "title", "artist", "relevant (y/n)"])
        for case in queries["free_text"]:
            songs = _recommend(pipeline, UserProfile(vibe=case["query"]), k)
            for rank, song in enumerate(songs, 1):
                writer.writerow([case["query"], rank, song.title, song.artist, ""])


def score_rating_sheet(path: Path) -> Dict[str, float]:
    """Precision from a filled-in sheet. Unrated rows are not counted."""
    by_request: Dict[str, List[bool]] = {}
    with open(path, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            answer = row["relevant (y/n)"].strip().lower()
            if not answer:
                continue
            if answer not in ("y", "n"):
                raise ValueError(f"rating must be y or n, got {answer!r}")
            by_request.setdefault(row["request"], []).append(answer == "y")
    if not by_request:
        raise ValueError("no rows have been rated")
    return {
        "precision": mean(mean(flags) for flags in by_request.values()),
        "requests": len(by_request),
        "ratings": sum(len(flags) for flags in by_request.values()),
    }
