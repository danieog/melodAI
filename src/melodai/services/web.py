"""Serves the web page in front of a local or remote ranking pipeline."""
import os
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from ..pipeline import RecommendationPipeline
from .ranking_api import create_app as create_api
from .remote import RemotePipeline

WEB_DIR = Path(__file__).resolve().parents[1] / "web"
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def create_app(pipeline=None) -> FastAPI:
    if pipeline is None:
        url = os.environ.get("MELODAI_API_URL")
        pipeline = RemotePipeline(url) if url else RecommendationPipeline.from_files()
    app = create_api(pipeline)

    @app.exception_handler(httpx.HTTPError)
    def ranking_down(request: Request, exc: httpx.HTTPError):
        return JSONResponse({"detail": "ranking service unavailable"}, status_code=502)

    @app.middleware("http")
    async def secure(request: Request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers.update(SECURITY_HEADERS)
        return response

    # Mounted last so the API routes take priority.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app
