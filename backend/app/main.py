"""MediScan AI — FastAPI entry point.

Run (from backend/):  uvicorn app.main:app --reload --port 8000
API docs:             http://localhost:8000/api/docs
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import ConfigurationError, ConnectionFailure, OperationFailure

from app import __version__
from app.core.config import get_settings
from app.db.repository import NotSetUp
from app.routers import analyses, auth, meta

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

log = logging.getLogger(__name__)
settings = get_settings()
app = FastAPI(
    title="MediScan AI",
    version=__version__,
    description="Safety-first multimodal AI system for liver health analysis. "
                "Informational tool only — not a medical diagnostic system.",
    docs_url="/api/docs",            # on Vercel only addresses under /api reach this app
    openapi_url="/api/openapi.json",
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


@app.exception_handler(NotSetUp)
def not_set_up(_: Request, exc: NotSetUp):
    return JSONResponse({"detail": str(exc)}, status_code=503)


@app.exception_handler(ConnectionFailure)
@app.exception_handler(ConfigurationError)
@app.exception_handler(OperationFailure)
def database_problem(_: Request, exc: Exception):
    log.error("MongoDB: %s", exc)
    return JSONResponse({"detail": "The database cannot be used right now, so nothing was saved. Please try again in a "
                                   "minute. If you run this site: check in MongoDB Atlas that Network Access allows "
                                   "0.0.0.0/0, and that the user name and password in MONGODB_URI are right."},
                        status_code=503)


@app.get("/")
def root():
    return {"name": "MediScan AI", "version": __version__, "docs": "/api/docs", "health": "/api/health"}
