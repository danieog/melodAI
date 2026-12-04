"""Command-line interface for MelodAI."""
import argparse
import logging
import sys

from dotenv import load_dotenv

from melodai import RecommendationPipeline, UserProfile
from melodai.ranking import STRATEGIES


def _ten_point(text: str) -> float:
    value = float(text)
    if not 0 <= value <= 10:
        raise argparse.ArgumentTypeError("must be between 0 and 10")
    return value / 10


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Get song recommendations.")
    parser.add_argument("--genre")
    parser.add_argument("--mood")
    parser.add_argument("--energy", type=_ten_point, help="0 (calm) to 10 (intense)")
    parser.add_argument("--acousticness", type=_ten_point, help="0 (electronic) to 10 (acoustic)")
    parser.add_argument("--vibe", default="", help="describe what you want in your own words")
    parser.add_argument("--liked", action="append", default=[], help="repeatable song title")
    parser.add_argument("--skipped", action="append", default=[], help="repeatable song title")
    parser.add_argument("--strategy", choices=STRATEGIES, default="balanced")
    parser.add_argument("-k", type=int, default=5, help="number of songs")
    parser.add_argument("--no-semantic", action="store_true", help="content-based ranking only")
    return parser.parse_args(argv)


def main(argv=None) -> None:
    args = parse_args(argv)
    load_dotenv()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # titles include non-Latin scripts

    profile = UserProfile(
        genre=args.genre,
        mood=args.mood,
        energy=args.energy,
        acousticness=args.acousticness,
        vibe=args.vibe,
        liked=args.liked,
        skipped=args.skipped,
    )
    pipeline = RecommendationPipeline.from_files(semantic=not args.no_semantic)
    result = pipeline.recommend(profile, k=args.k, strategy=args.strategy)

    print(
        f"\nTop {len(result.recommendations)} of {len(pipeline.songs)} songs "
        f"(strategy: {args.strategy})\n"
    )
    for number, rec in enumerate(result.recommendations, 1):
        print(f"{number:>2}. {rec.song.title} - {rec.song.artist} [{rec.song.genre}]")
        print(
            f"    score {rec.score * 10:.1f}/10 | confidence {rec.confidence:.2f} "
            f"({rec.confidence_label})"
        )
        print(f"    {'; '.join(rec.reasons)}")

    if result.warning:
        print(f"\n{result.warning}")
    if result.explanation_source == "llm":
        print(f"\nAI explanation:\n{result.explanation}")
    elif result.error:
        print(f"\nAI explanation unavailable: {result.error}")


if __name__ == "__main__":
    main()
