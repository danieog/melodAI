"""Ranking service: scoring, confidence and explanations. Loads no ML model.

    uvicorn melodai.services.ranking_api:create_app --factory --app-dir src --port 8000

Set MELODAI_RETRIEVAL_URLS to one or more retrieval services (comma-separated).
Without it, ranking is content-based only.
"""
import os
from dataclasses import asdict
from typing import List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .. import ingestion
from ..models import UserProfile
from ..pipeline import RecommendationPipeline
from .remote import RemoteRetriever


class ProfileBody(BaseModel):
    genre: Optional[str] = Field(default=None, max_length=50)
    mood: Optional[str] = Field(default=None, max_length=50)
    energy: Optional[float] = Field(default=None, ge=0, le=1)
    acousticness: Optional[float] = Field(default=None, ge=0, le=1)
    vibe: str = Field(default="", max_length=500)
    liked: List[str] = Field(default_factory=list, max_length=20)
    skipped: List[str] = Field(default_factory=list, max_length=20)


class RecommendRequest(BaseModel):
    profile: ProfileBody
    k: int = Field(default=5, ge=0, le=50)
    strategy: str = "balanced"
    explain: bool = True


def create_app(pipeline: Optional[RecommendationPipeline] = None) -> FastAPI:
    if pipeline is None:
        load_dotenv()
        urls = os.environ.get("MELODAI_RETRIEVAL_URLS", "")
        pipeline = RecommendationPipeline(
            *ingestion.load_catalog(),
            RemoteRetriever(urls.split(",")) if urls.strip() else None,
        )

    app = FastAPI(title="MelodAI ranking")
    version = ingestion.catalog_version(pipeline.songs, pipeline.docs)

    @app.get("/health")
    def health():
        return {"status": "ok", "songs": len(pipeline.songs), "catalog": version}

    @app.get("/catalog")
    def catalog():
        return {"songs": [asdict(s) for s in pipeline.songs], "docs": pipeline.docs,
                "llm": pipeline.llm_available}

    @app.get("/options")
    def options():
        return {"genres": sorted({s.genre for s in pipeline.songs}, key=str.casefold),
                "moods": sorted({s.mood for s in pipeline.songs}),
                "songs": len(pipeline.songs), "llm": pipeline.llm_available}

    @app.post("/recommend")
    def recommend(request: RecommendRequest):
        try:
            result = pipeline.recommend(
                UserProfile(**request.profile.model_dump()),
                k=request.k,
                strategy=request.strategy,
                explain=request.explain,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return asdict(result)

    return app
