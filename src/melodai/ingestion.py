"""Load and validate the song catalog and the knowledge-base documents."""
import csv
import hashlib
import json
import logging
import os
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List, Tuple

from .models import Song

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
SONGS_PATH = DATA_DIR / "songs.csv"
DOC_PATHS = (DATA_DIR / "genre_docs.json", DATA_DIR / "mood_docs.json")

REQUIRED_COLUMNS = {"id", "title", "artist", "genre", "mood", "energy", "acousticness"}


def _unit(value: str) -> float:
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise ValueError(f"expected a value between 0 and 1, got {value}")
    return number


def _parse_row(row: Dict[str, str]) -> Song:
    title, artist = row["title"].strip(), row["artist"].strip()
    if not title or not artist:
        raise ValueError("title and artist are required")
    decade = (row.get("release_decade") or "").strip()
    return Song(
        id=int(row["id"]),
        title=title,
        artist=artist,
        genre=row["genre"].strip(),
        mood=row["mood"].strip(),
        energy=_unit(row["energy"]),
        acousticness=_unit(row["acousticness"]),
        tempo_bpm=float(row.get("tempo_bpm") or 0),
        valence=_unit(row.get("valence") or "0.5"),
        danceability=_unit(row.get("danceability") or "0.5"),
        popularity=int(row.get("popularity") or 50),
        release_decade=int(decade) if decade else None,
        mood_tags=row.get("mood_tags") or "",
        explicit=bool(int(row.get("explicit") or 0)),
        duration_sec=int(row.get("duration_sec") or 0),
        youtube_url=row.get("youtube_url") or "",
    )


def load_songs(path: Path = SONGS_PATH) -> List[Song]:
    """Read the catalog. Invalid rows and repeated ids are skipped and logged."""
    songs: List[Song] = []
    seen = set()
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} is missing columns: {sorted(missing)}")
        for line, row in enumerate(reader, start=2):
            try:
                song = _parse_row(row)
            except (ValueError, TypeError, AttributeError) as exc:
                logger.warning("Skipping line %d of %s: %s", line, path, exc)
                continue
            if song.id in seen:
                logger.warning("Skipping line %d of %s: repeated id %d", line, path, song.id)
                continue
            seen.add(song.id)
            songs.append(song)
    return songs


def load_docs(paths=DOC_PATHS) -> List[Dict]:
    """Read genre and mood documents. Missing files are skipped."""
    docs: List[Dict] = []
    for path in map(Path, paths):
        if not path.exists():
            logger.warning("Knowledge file not found: %s", path)
            continue
        with open(path, encoding="utf-8") as handle:
            docs.extend(json.load(handle))
    return docs


def catalog_version(songs: List[Song], docs: List[Dict]) -> str:
    """A short fingerprint, so services can show which catalog they loaded."""
    content = json.dumps([[asdict(s) for s in songs], docs], sort_keys=True)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]


def write_snapshot(path: Path, songs: List[Song], docs: List[Dict]) -> str:
    """Publish a validated catalog for the services to read."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    version = catalog_version(songs, docs)
    data = {"version": version, "songs": [asdict(s) for s in songs], "docs": docs}
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data), encoding="utf-8")
    os.replace(temporary, path)  # readers never see a half-written file
    return version


def load_catalog() -> Tuple[List[Song], List[Dict]]:
    """The snapshot named by MELODAI_CATALOG, otherwise the files in data/."""
    snapshot = os.environ.get("MELODAI_CATALOG")
    if not snapshot:
        return load_songs(), load_docs()
    data = json.loads(Path(snapshot).read_text(encoding="utf-8"))
    return [Song(**s) for s in data["songs"]], data["docs"]
