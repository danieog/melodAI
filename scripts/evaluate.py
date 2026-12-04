"""Measure recommendation quality.

    py scripts/evaluate.py                      # metrics against baselines
    py scripts/evaluate.py --export ratings.csv # sheet to rate by hand
    py scripts/evaluate.py --score ratings.csv  # precision from your ratings
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from melodai import RecommendationPipeline, evaluation  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--export", type=Path, help="write a rating sheet")
    parser.add_argument("--score", type=Path, help="score a filled-in rating sheet")
    args = parser.parse_args()

    if args.score:
        result = evaluation.score_rating_sheet(args.score)
        print(
            f"Human-rated precision: {result['precision']:.2f} "
            f"({result['ratings']} ratings over {result['requests']} requests)"
        )
        return

    queries = evaluation.load_queries()
    pipeline = RecommendationPipeline.from_files()
    if args.export:
        evaluation.export_rating_sheet(pipeline, queries, args.export, args.k)
        print(f"Wrote {args.export}. Fill the last column with y or n.")
        return

    content_only = RecommendationPipeline.from_files(semantic=False)
    for group, systems in evaluation.evaluate(pipeline, content_only, queries, args.k).items():
        count = len(queries[group])
        print(f"\n{group} ({count} requests, k={args.k})")
        print(f"  {'system':<14}{'precision':>10}{'nDCG':>8}")
        for name, metrics in systems.items():
            print(f"  {name:<14}{metrics['precision']:>10.2f}{metrics['ndcg']:>8.2f}")


if __name__ == "__main__":
    main()
