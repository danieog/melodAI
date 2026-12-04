"""Retrieval service: embedding model and vector index only.

    uvicorn melodai.services.retrieval_api:create_app --factory --app-dir src --port 8001

Each replica builds the same index from the same catalog, so any replica can
answer any request.
"""
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional

from fastapi import FastAPI
from pydantic import BaseModel, Field

from .. import ingestion
from ..retrieval import SemanticRetriever


class RetrieveRequest(BaseModel):
    query: str = Field(max_length=2000)
    n: int = Field(ge=0, le=500)
    candidate_ids: List[int] = Field(default_factory=list, max_length=2000)
    n_docs: int = Field(default=2, ge=0, le=10)


def create_app(retriever: Optional[SemanticRetriever] = None, songs=None, docs=None) -> FastAPI:
    if songs is None or docs is None:
        loaded_songs, loaded_docs = ingestion.load_catalog()
        songs = loaded_songs if songs is None else songs
        docs = loaded_docs if docs is None else docs
    version = ingestion.catalog_version(songs, docs)
    if retriever is None:
        threads = os.environ.get("MELODAI_TORCH_THREADS")
        if threads:  # stops replicas on one machine competing for every core
            import torch

            torch.set_num_threads(int(threads))
        retriever = SemanticRetriever()
    retriever.index_songs(songs)
    retriever.index_docs(docs)

    app = FastAPI(title="MelodAI retrieval")

    @app.get("/health")
    def health():
        return {"status": "ok", "songs": len(songs), "docs": len(docs),
                "catalog": version}

    # One search at a time per replica. Running many at once made their threads
    # compete for the same CPUs. Add replicas to search in parallel.
    worker = ThreadPoolExecutor(max_workers=1)

    @app.post("/retrieve")
    async def retrieve(request: RetrieveRequest):
        hits, similarity, found = await asyncio.get_running_loop().run_in_executor(
            worker, retriever.retrieve,
            request.query, request.n, request.candidate_ids, request.n_docs,
        )
        return {"hits": hits, "similarity": similarity, "docs": found}

    return app
