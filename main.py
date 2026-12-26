from pathlib import Path

import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from config import Config
from logging_setup import setup_logging
from db.database import init_db
from middlewares import global_middleware

from system.process_manager import process_manager
from video.downloader import youtube_downloader
from video.processor import video_processor

# Import routers
from auth.routes import router as auth_router
from jobs.routes import router as jobs_router
from billing.routes import router as billing_router
from fonts.routes import router as fonts_router
from system.routes import router as system_router


# Setup
logger = setup_logging()
init_db()

# App
app = FastAPI(
    title="ShortsAI Backend",
    version="3.3.0"
)

app.mount("/api/uploads", StaticFiles(directory="uploads"), name="uploads")

# ──────────────────────────────────────────────────────────────
# MIDDLEWARE
# ──────────────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

app.middleware("http")(global_middleware)

# ──────────────────────────────────────────────────────────────
# ROTAS DA API
# ──────────────────────────────────────────────────────────────

app.include_router(auth_router)
app.include_router(jobs_router)
app.include_router(billing_router)
app.include_router(fonts_router)
app.include_router(system_router)

# ──────────────────────────────────────────────────────────────
# ENTRY POINT
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        reload=False
    )