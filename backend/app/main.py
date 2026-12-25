"""MediScan AI — FastAPI entry point.

Run (from backend/):  uvicorn app.main:app --reload --port 8000
API docs:             http://localhost:8000/docs
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.core.config import get_settings
from app.routers import analyses, auth, meta

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings = get_settings()
app = FastAPI(
    title="MediScan AI",
    version=__version__,
    description="Safety-first multimodal AI system for liver health analysis. "
                "Informational tool only — not a medical diagnostic system.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(meta.router)
app.include_router(analyses.router)


@app.get("/")
def root():
    return {"name": "MediScan AI", "version": __version__, "docs": "/docs", "health": "/api/health"}
