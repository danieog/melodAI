"""Retrieval service: embedding model and vector index only.

    uvicorn melodai.services.retrieval_api:create_app --factory --app-dir src --port 8001

Each replica builds the same index from the same catalog, so any replica can
answer any request.
"""
import os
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
    songs = ingestion.load_songs() if songs is None else songs
    docs = ingestion.load_docs() if docs is None else docs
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
        return {"status": "ok", "songs": len(songs), "docs": len(docs)}

    @app.post("/retrieve")
    def retrieve(request: RetrieveRequest):
        hits, similarity, found = retriever.retrieve(
            request.query, request.n, request.candidate_ids, request.n_docs
        )
        return {"hits": hits, "similarity": similarity, "docs": found}

    return app
