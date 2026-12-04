"""Ingestion job: validate the raw data and publish a catalog snapshot.

    python -m melodai.ingest --out catalog.json

Needs only the standard library. Point MELODAI_CATALOG at the output to make the
retrieval and ranking services use it.
"""
import argparse
import logging
from pathlib import Path

from . import ingestion


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--songs", type=Path, default=ingestion.SONGS_PATH)
    parser.add_argument("--docs", type=Path, nargs="*", default=list(ingestion.DOC_PATHS))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    songs = ingestion.load_songs(args.songs)
    if not songs:  # keep the previous snapshot instead of publishing an empty one
        raise SystemExit(f"no valid songs in {args.songs}; nothing published")
    docs = ingestion.load_docs(args.docs)
    version = ingestion.write_snapshot(args.out, songs, docs)
    print(f"published {len(songs)} songs and {len(docs)} documents, version {version}")


if __name__ == "__main__":
    main()
