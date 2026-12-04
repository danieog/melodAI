import pytest

from melodai import UserProfile
from melodai.ingestion import load_docs, load_songs
from melodai import ingest, ingestion

HEADER = "id,title,artist,genre,mood,energy,acousticness\n"


def write(tmp_path, body):
    path = tmp_path / "songs.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def test_catalog_has_over_1000_unique_songs():
    songs = load_songs()
    assert len(songs) > 1000
    assert len({s.id for s in songs}) == len(songs)
    assert len({(s.title.casefold(), s.artist.casefold()) for s in songs}) == len(songs)


def test_catalog_has_no_near_duplicate_songs():
    def key(song):
        artist = song.artist.split(",")[0].casefold().removeprefix("the ")
        return song.title.casefold(), artist

    songs = load_songs()
    assert len({key(s) for s in songs}) == len(songs)


def test_every_catalog_genre_and_mood_has_a_knowledge_document():
    songs, docs = load_songs(), load_docs()
    names = {(d["type"], d["name"]) for d in docs}
    assert {("genre", s.genre) for s in songs} <= names
    assert {("mood", s.mood) for s in songs} <= names


def test_invalid_rows_and_repeated_ids_are_skipped(tmp_path):
    path = write(tmp_path, (
        "1,Good,A,pop,happy,0.5,0.5\n"
        "2,Out of range,A,pop,happy,7,0.5\n"
        "3,Not a number,A,pop,happy,loud,0.5\n"
        "4,,A,pop,happy,0.5,0.5\n"
        "1,Repeated id,A,pop,happy,0.5,0.5\n"
        "5,Short row,A\n"
    ))
    assert [s.title for s in load_songs(path)] == ["Good"]


def test_missing_optional_columns_get_defaults(tmp_path):
    song = load_songs(write(tmp_path, "1,Bare,A,pop,happy,0.5,0.5\n"))[0]
    assert (song.popularity, song.release_decade, song.mood_tags) == (50, None, "")


def test_empty_catalog_loads_as_empty_list(tmp_path):
    assert load_songs(write(tmp_path, "")) == []


def test_missing_required_column_is_an_error(tmp_path):
    path = tmp_path / "songs.csv"
    path.write_text("id,title\n1,x\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        load_songs(path)


def test_missing_knowledge_files_are_skipped(tmp_path):
    assert load_docs([tmp_path / "nope.json"]) == []


def test_blank_preferences_become_none():
    profile = UserProfile(genre="  ", mood="", vibe="   ")
    assert (profile.genre, profile.mood, profile.vibe) == (None, None, "")


@pytest.mark.parametrize("field", ["energy", "acousticness"])
def test_profile_rejects_out_of_range_values(field):
    with pytest.raises(ValueError):
        UserProfile(**{field: 7})


def test_ingestion_job_publishes_what_the_services_load(tmp_path, monkeypatch):
    out = tmp_path / "catalog.json"
    ingest.main(["--out", str(out)])
    monkeypatch.setenv("MELODAI_CATALOG", str(out))
    assert ingestion.load_catalog() == (ingestion.load_songs(), ingestion.load_docs())
    assert not out.with_name("catalog.json.tmp").exists()


def test_ingestion_job_keeps_the_old_snapshot_if_there_are_no_songs(tmp_path):
    empty, out = tmp_path / "songs.csv", tmp_path / "catalog.json"
    empty.write_text("id,title,artist,genre,mood,energy,acousticness\n", encoding="utf-8")
    out.write_text("previous", encoding="utf-8")
    with pytest.raises(SystemExit):
        ingest.main(["--songs", str(empty), "--out", str(out)])
    assert out.read_text(encoding="utf-8") == "previous"
