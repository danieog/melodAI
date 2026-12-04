import pytest

from conftest import make_song
from melodai import UserProfile
from melodai.ranking import (
    STRATEGIES, content_score, diversity_rerank, score_candidate, sort_key,
)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_weights_sum_to_one_and_perfect_match_scores_one(strategy, songs, pop_fan):
    assert sum(STRATEGIES[strategy].values()) == pytest.approx(1.0)
    assert content_score(pop_fan, songs[0], strategy)[0] == pytest.approx(1.0)


def test_matching_song_ranks_first(songs, pop_fan):
    ranked = sorted((score_candidate(pop_fan, s, None) for s in songs), key=sort_key)
    assert ranked[0].song.title == "Pop Sunshine"


def test_strategy_changes_which_song_wins():
    profile = UserProfile(genre="jazz", mood="happy")
    jazz = make_song(1, genre="jazz", mood="sad")
    happy = make_song(2, genre="pop", mood="happy")
    for strategy, winner in (("genre_first", jazz), ("mood_first", happy)):
        scores = {s.id: content_score(profile, s, strategy)[0] for s in (jazz, happy)}
        assert max(scores, key=scores.get) == winner.id


def test_unknown_strategy_is_an_error(songs, pop_fan):
    with pytest.raises(ValueError):
        content_score(pop_fan, songs[0], "loudest")


def test_every_score_comes_with_reasons(songs, pop_fan):
    assert len(score_candidate(pop_fan, songs[0], 0.5).reasons) == 5


# ── Sparse inputs ────────────────────────────────────────────────────────────

def test_empty_profile_has_no_content_score_and_low_confidence():
    rec = score_candidate(UserProfile(), make_song(1, popularity=99), None)
    assert (rec.content_score, rec.score, rec.confidence_label) == (None, 0.0, "Low")
    assert "popularity" in rec.reasons[0]


def test_single_preference_is_not_penalised_for_blanks():
    assert content_score(UserProfile(genre="pop"), make_song(1))[0] == 1.0


def test_more_preferences_give_more_confidence(songs, pop_fan):
    sparse = score_candidate(UserProfile(genre="pop"), songs[0], None)
    full = score_candidate(pop_fan, songs[0], None)
    assert sparse.score == full.score == 1.0
    assert sparse.confidence < full.confidence


# ── Ambiguous inputs ─────────────────────────────────────────────────────────

def test_unknown_genre_and_mood_give_low_confidence(songs):
    profile = UserProfile(genre="polka", mood="wistful")
    for song in songs:
        rec = score_candidate(profile, song, None)
        assert (rec.score, rec.confidence) == (0.0, 0.0)


def test_genre_and_mood_matching_ignores_case(songs):
    assert content_score(UserProfile(genre="POP", mood="Happy"), songs[0])[0] == 1.0


def test_conflicting_preferences_never_reach_high_confidence(songs):
    profile = UserProfile(genre="lofi", mood="intense", energy=1.0, acousticness=1.0)
    for song in songs:
        assert score_candidate(profile, song, None).confidence_label != "High"


def test_disagreeing_signals_lower_confidence(songs, pop_fan):
    agree = score_candidate(pop_fan, songs[0], 0.6)
    disagree = score_candidate(pop_fan, songs[0], 0.0)
    assert disagree.confidence < agree.confidence


@pytest.mark.parametrize("similarity", [None, -1.0, 0.0, 0.3, 1.0])
def test_scores_and_confidence_stay_in_bounds(similarity, songs):
    profile = UserProfile(genre="pop", liked=["Pop Sunshine"], skipped=["Rock Thunder"])
    for song in songs:
        rec = score_candidate(profile, song, similarity)
        assert 0.0 <= rec.score <= 1.0
        assert 0.0 <= rec.confidence <= 1.0


def test_liked_raises_and_skipped_lowers_the_score(songs):
    base = UserProfile(energy=0.5)
    plain = content_score(base, songs[0])[0]
    assert content_score(UserProfile(energy=0.5, liked=["pop sunshine"]), songs[0])[0] > plain
    assert content_score(UserProfile(energy=0.5, skipped=["Pop Sunshine"]), songs[0])[0] < plain


# ── Diversity ────────────────────────────────────────────────────────────────

def ranked_songs(profile, songs):
    return sorted((score_candidate(profile, s, None) for s in songs), key=sort_key)


def test_diversity_limits_repeat_artists():
    songs = [make_song(i, artist="Same") for i in range(1, 5)] + [make_song(5), make_song(6)]
    top = diversity_rerank(ranked_songs(UserProfile(genre="pop"), songs), 4, max_per_genre=None)
    assert [r.song.artist for r in top].count("Same") == 2


def test_diversity_fills_slots_when_limits_cannot_be_met():
    songs = [make_song(i, artist="Same") for i in range(1, 5)]
    assert len(diversity_rerank(ranked_songs(UserProfile(), songs), 4)) == 4


@pytest.mark.parametrize("k", [0, -1])
def test_diversity_with_no_slots(k, songs, pop_fan):
    assert diversity_rerank(ranked_songs(pop_fan, songs), k) == []
