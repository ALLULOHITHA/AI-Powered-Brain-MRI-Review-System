"""FastAPI application entry point for the upgraded Brain MRI Review Assistant."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import (
    CORS_ORIGINS,
    GROQ_API_KEY,
    GROQ_JUDGE_MODEL,
    GROQ_MODEL,
    MAX_FILE_SIZE_MB,
    MAX_UPLOAD_FILES,
    PRIVATE_UPLOADS_DIR,
)
from app.database import init_db
from app.routes import analyses, auth, evaluation
from app.services.inference_service import get_inference_service

app = FastAPI(
    title="Brain MRI Review Assistant API",
    description=(
        "Authenticated, SQLite-backed AI-assisted Brain MRI review backend supporting "
        "multi-image batch uploads, batched PyTorch inference with Grad-CAM, cautious Groq "
        "summaries with deterministic + LLM-judge evaluation, simulated human verification, "
        "and downloadable PDF reports."
    ),
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    # Load trained PyTorch model ONCE on server startup
    get_inference_service()


app.include_router(auth.router, prefix="/api", tags=["Auth & Admin"])
app.include_router(analyses.router, prefix="/api", tags=["Analyses"])
app.include_router(evaluation.router, prefix="/api", tags=["Evaluation"])


@app.get("/api/health", tags=["Health"])
def health_check():
    svc = get_inference_service()
    return {
        "status": "ok",
        "version": "2.0.0",
        "model_loaded": svc.is_loaded,
        "model_architecture": svc.metadata.get("architecture_display") if svc.is_loaded else None,
        "classes": svc.classes if svc.is_loaded else [],
        "groq_configured": bool(GROQ_API_KEY),
        "groq_model": GROQ_MODEL if GROQ_API_KEY else None,
        "groq_judge_model": GROQ_JUDGE_MODEL if GROQ_API_KEY else None,
        "max_upload_files": MAX_UPLOAD_FILES,
        "max_file_size_mb": MAX_FILE_SIZE_MB,
        "private_storage_ready": PRIVATE_UPLOADS_DIR.exists(),
    }


@app.get("/", tags=["Health"])
def root():
    return {
        "service": "Brain MRI Review Assistant API v2",
        "docs": "/docs",
        "health": "/api/health",
    }
