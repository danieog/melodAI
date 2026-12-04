import pytest

from conftest import WordHashEmbedder
from melodai import UserProfile
from melodai.retrieval import SemanticRetriever, profile_to_query


def test_search_returns_closest_song_first(retriever, songs):
    retriever.index_songs(songs)
    hits = retriever.search_songs("rain study", 2)
    assert len(hits) == 2
    assert max(hits, key=hits.get) == 2


def test_similarities_agree_with_search(retriever, songs):
    retriever.index_songs(songs)
    hits = retriever.search_songs("loud driving rock", 4)
    direct = retriever.similarities("loud driving rock", hits)
    for song_id, value in hits.items():
        assert direct[song_id] == pytest.approx(value, abs=1e-4)


def test_asking_for_more_than_exists_returns_everything(retriever, songs, docs):
    retriever.index_songs(songs)
    retriever.index_docs(docs)
    assert len(retriever.search_songs("music", 500)) == len(songs)
    assert len(retriever.search_docs("music", 500)) == len(docs)


def test_search_before_indexing_returns_nothing(retriever):
    assert retriever.search_songs("pop", 3) == {}
    assert retriever.similarities("pop", [1]) == {}
    assert retriever.search_docs("pop") == []


def test_empty_catalog_and_no_documents(retriever):
    retriever.index_songs([])
    retriever.index_docs([])
    assert retriever.search_songs("pop", 3) == {}
    assert retriever.search_docs("pop") == []


@pytest.mark.parametrize("query", ["", "   "])
def test_blank_query_returns_nothing(query, retriever, songs, docs):
    retriever.index_songs(songs)
    retriever.index_docs(docs)
    assert retriever.search_songs(query, 3) == {}
    assert retriever.search_docs(query) == []


def test_query_text_for_sparse_profiles():
    assert profile_to_query(UserProfile()) == ""
    assert profile_to_query(UserProfile(mood="sad")) == "sad mood"
    assert profile_to_query(UserProfile(vibe="rainy drive")) == "rainy drive"


def test_two_retrievers_do_not_share_an_index(songs):
    first = SemanticRetriever(embedder=WordHashEmbedder())
    second = SemanticRetriever(embedder=WordHashEmbedder())
    first.index_songs(songs)
    second.index_songs(songs[:1])
    assert len(first.search_songs("music", 10)) == len(songs)


# ── Real embedding model (downloads all-MiniLM-L6-v2 on first run) ───────────

@pytest.fixture(scope="module")
def real_retriever():
    return SemanticRetriever()


def test_real_model_matches_paraphrases(real_retriever, songs):
    real_retriever.index_songs(songs)
    hits = real_retriever.search_songs("quiet background for revising on a wet day", 1)
    assert list(hits) == [2]


def test_real_model_rates_gibberish_below_a_clear_request(real_retriever, songs):
    real_retriever.index_songs(songs)
    clear = max(real_retriever.search_songs("calm smooth jazz at night", 4).values())
    gibberish = max(real_retriever.search_songs("zxqv blorp fnargle", 4).values())
    assert gibberish < clear
