"""Build data/songs.csv from the hand-picked seed songs plus a public dataset.

Source (BSD license): https://huggingface.co/datasets/maharshipandya/spotify-tracks-dataset
Download its dataset.csv, then run:
    py scripts/build_catalog.py path/to/dataset.csv
Songs listed in data/no_preview.csv are left out: no Apple preview was found for them.
"""
import argparse
import csv
import re
from collections import Counter
from pathlib import Path
from urllib.parse import quote_plus

import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data"

# dataset genre -> MelodAI genre. The dataset's "funk" and "reggae" tags are
# left out: they are largely rap, Brazilian funk and reggaeton.
GENRES = {
    "pop": "pop", "rock": "rock", "hip-hop": "hip-hop", "r-n-b": "R&B", "jazz": "jazz",
    "electronic": "electronic", "k-pop": "K-pop", "indie-pop": "indie pop",
    "alternative": "alternative", "soul": "soul", "trip-hop": "trip-hop",
    "grunge": "grunge", "folk": "folk",
    "punk-rock": "punk rock", "synth-pop": "synth-pop", "country": "country",
    "j-pop": "J-pop",
}
PER_GENRE = 60
PER_ARTIST = 4


def derive_mood(valence: float, energy: float, danceability: float) -> str:
    """Approximate a mood label from audio features."""
    if energy >= 0.75:
        if valence >= 0.6:
            return "energetic"
        return "confident" if valence >= 0.35 and danceability >= 0.6 else "intense"
    if valence < 0.3:
        return "sad"
    if energy <= 0.45:
        return "chill" if valence >= 0.4 else "sad"
    if valence >= 0.65:
        return "happy"
    return "uplifting" if valence >= 0.45 else "moody"


def derive_tags(row) -> str:
    tags = []
    if row.danceability >= 0.7:
        tags.append("danceable")
    if row.acousticness >= 0.7:
        tags.append("acoustic")
    if row.energy >= 0.8:
        tags.append("high-energy")
    elif row.energy <= 0.35:
        tags.append("mellow")
    if row.valence >= 0.7:
        tags.append("bright")
    elif row.valence <= 0.3:
        tags.append("dark")
    if row.instrumentalness >= 0.6:
        tags.append("instrumental")
    return "|".join(tags)


def _clean(text: str) -> str:
    return re.sub(r"\W+", "", text.casefold())


def song_key(title: str, artist: str) -> tuple:
    """Treat remasters, remixes and featured-artist variants as the same song."""
    base = re.split(r"\s+-\s+|\s*[\(\[]", title)[0] or title
    first = re.sub(r"^the\s+", "", re.split(r"[,;]", artist)[0].strip(), flags=re.IGNORECASE)
    return _clean(base), _clean(first)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="dataset.csv from Hugging Face")
    args = parser.parse_args()

    with open(DATA_DIR / "seed_songs.csv", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames
        songs = list(reader)
    seen = {song_key(s["title"], s["artist"]) for s in songs}
    artists: Counter = Counter()
    next_id = max(int(s["id"]) for s in songs) + 1

    tracks = pd.read_csv(args.source).dropna(subset=["track_name", "artists"])
    tracks = tracks[
        tracks.duration_ms.between(60_000, 600_000)
        & (tracks.speechiness <= 0.66)
        & (tracks.tempo > 0)
    ].sort_values(["popularity", "track_id"], ascending=[False, True])

    for source_genre, genre in GENRES.items():
        added = 0
        for row in tracks[tracks.track_genre == source_genre].itertuples():
            if added == PER_GENRE:
                break
            names = row.artists.split(";")
            key = song_key(row.track_name, names[0])
            if key in seen or artists[names[0]] >= PER_ARTIST:
                continue
            seen.add(key)
            artists[names[0]] += 1
            added += 1
            search = quote_plus(f"{names[0]} {row.track_name} audio")
            songs.append({
                "id": next_id,
                "title": row.track_name,
                "artist": ", ".join(names),
                "genre": genre,
                "mood": derive_mood(row.valence, row.energy, row.danceability),
                "energy": round(row.energy, 3),
                "tempo_bpm": round(row.tempo),
                "valence": round(row.valence, 3),
                "danceability": round(row.danceability, 3),
                "acousticness": round(row.acousticness, 3),
                "popularity": int(row.popularity),
                "release_decade": "",  # not in the source dataset
                "mood_tags": derive_tags(row),
                "explicit": int(row.explicit),
                "duration_sec": round(row.duration_ms / 1000),
                "youtube_url": f"https://www.youtube.com/results?search_query={search}",
            })
            next_id += 1

    # Filtered last, so every other song keeps its id and its place in the sample.
    skipped = DATA_DIR / "no_preview.csv"
    if skipped.exists():
        with open(skipped, newline="", encoding="utf-8") as handle:
            gone = {song_key(s["title"], s["artist"]) for s in csv.DictReader(handle)}
        songs = [s for s in songs if song_key(s["title"], s["artist"]) not in gone]

    with open(DATA_DIR / "songs.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(songs)
    print(f"Wrote {len(songs)} songs to {DATA_DIR / 'songs.csv'}")


if __name__ == "__main__":
    main()
