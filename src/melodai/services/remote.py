"""HTTP clients that stand in for local components."""
import itertools
from dataclasses import asdict
from typing import Dict, Iterable, List

import httpx

from ..models import Recommendation, Song, UserProfile
from ..pipeline import Result
from ..retrieval import RetrievalUnavailable


class RemoteRetriever:
    """Spreads requests over retrieval replicas and skips ones that fail.

    Connections are not kept alive, so a load balancer or Docker's DNS can also
    distribute requests. The client itself is shared because creating one is slow.
    """

    def __init__(self, urls: Iterable[str], post=None, timeout: float = 15.0):
        self.urls = [u.strip().rstrip("/") for u in urls if u.strip()]
        if not self.urls:
            raise ValueError("at least one retrieval URL is required")
        if post is None:
            limits = httpx.Limits(max_keepalive_connections=0)
            post = httpx.Client(limits=limits, trust_env=False).post
        self._post = post
        self._timeout = timeout
        self._turn = itertools.count()

    def index_songs(self, songs) -> None:
        """The service indexes its own copy of the catalog."""

    def index_docs(self, docs) -> None:
        """The service indexes its own copy of the documents."""

    def retrieve(self, query: str, n: int, candidate_ids=(), n_docs: int = 2):
        body = {"query": query[:2000], "n": n, "candidate_ids": list(candidate_ids),
                "n_docs": n_docs}
        start = next(self._turn)
        failure = None
        for offset in range(len(self.urls)):
            url = self.urls[(start + offset) % len(self.urls)]
            try:
                response = self._post(f"{url}/retrieve", json=body, timeout=self._timeout)
                response.raise_for_status()
                data = response.json()
                return (
                    {int(i): v for i, v in data["hits"].items()},
                    {int(i): v for i, v in data["similarity"].items()},
                    data["docs"],
                )
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                failure = exc
        raise RetrievalUnavailable(str(failure))


class RemotePipeline:
    """What the web app uses when ranking runs as its own service."""

    def __init__(self, url: str, client: httpx.Client = None):
        # No keep-alive, so requests can reach different ranking replicas.
        self._client = client or httpx.Client(
            base_url=url.rstrip("/"), timeout=60.0,
            limits=httpx.Limits(max_keepalive_connections=0),
        )
        response = self._client.get("/catalog")
        response.raise_for_status()
        data = response.json()
        self.songs: List[Song] = [Song(**s) for s in data["songs"]]
        self.docs: List[Dict] = data["docs"]
        self.llm_available: bool = data["llm"]

    def recommend(self, profile: UserProfile, k: int = 5, strategy: str = "balanced",
                  explain: bool = True) -> Result:
        response = self._client.post("/recommend", json={
            "profile": asdict(profile), "k": k, "strategy": strategy, "explain": explain,
        })
        response.raise_for_status()
        data = response.json()
        data["recommendations"] = [
            Recommendation(song=Song(**r.pop("song")), **r) for r in data["recommendations"]
        ]
        data["semantic_hits"] = [Song(**s) for s in data["semantic_hits"]]
        return Result(**data)
