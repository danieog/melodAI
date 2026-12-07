"""Find a 30-second preview of a catalog song with Apple's iTunes Search API.

Only the song's title and artist are sent. Apple asks that previews appear with a
link to the store, so one is returned with each.
"""
import re
import unicodedata
from typing import Optional
from urllib.parse import urlsplit

import httpx

from ..models import Song

SEARCH_URL = "https://itunes.apple.com/search"


def _base(title: str) -> str:
    """A title without brackets or "- Remastered" style suffixes."""
    return re.split(r"\s+-\s+|\s*[\(\[]", title)[0] or title


def _plain(text: str) -> str:
    """Comparable form: the base title or name, without accents, "the" or punctuation."""
    # Only Latin accents are dropped, so Japanese voiced marks still count.
    letters = re.sub(r"[\u0300-\u036f]", "", unicodedata.normalize("NFKD", _base(text)))
    base = unicodedata.normalize("NFC", letters)
    return re.sub(r"\W+", "", re.sub(r"^the\s+", "", base.casefold()))


def _from_apple(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "").endswith(".apple.com")


class PreviewFinder:
    def __init__(self, client: Optional[httpx.Client] = None):
        self._client = client or httpx.Client(timeout=8.0)
        self._found = {}  # answers by song id, so Apple is asked once per song

    def find(self, song: Song) -> Optional[dict]:
        """{"url", "link"} for the same title by the same artist, otherwise None."""
        if song.id not in self._found:
            self._found[song.id] = self._search(song)
        return self._found[song.id]

    def _search(self, song: Song) -> Optional[dict]:
        artist = song.artist.split(",")[0].strip()
        # Many Japanese songs are listed by their own titles only in Japan's store.
        countries = ["US", "JP"] if song.genre == "J-pop" else ["US"]
        for country in countries:
            # Suffixes such as "- Remastered" can hide a song from the search.
            for title in dict.fromkeys([song.title, _base(song.title)]):
                response = self._client.get(SEARCH_URL, params={
                    "term": f"{title} {artist}", "media": "music",
                    "entity": "song", "country": country, "limit": 200,
                })
                response.raise_for_status()
                match = self._match(song.title, artist, response.json()["results"])
                if match:
                    return match
        return None

    @staticmethod
    def _match(title: str, artist: str, results: list) -> Optional[dict]:
        """Playing a different song would be worse than playing nothing."""
        title, artist = _plain(title), _plain(artist)
        for item in results:
            name = _plain(item.get("artistName", ""))
            track = item.get("trackName", "")
            # The catalog may name the featured artist, as in "(feat. Bruno Mars)".
            featured = re.search(r"[\(\[]feat\.? ([^\)\]]+)", track)
            by_artist = name and (artist in name or name in artist
                                  or bool(featured) and artist in _plain(featured[1]))
            url, link = item.get("previewUrl", ""), item.get("trackViewUrl", "")
            if (_plain(track) == title and by_artist
                    and _from_apple(url) and _from_apple(link)):
                return {"url": url, "link": link}
        return None
