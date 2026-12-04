from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import alerts, cameras, detection, health, staff, zones
from app.config import get_settings
from app.services.model_registry import get_model_registry

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_model_registry().start_loading()
    yield


app = FastAPI(
    title="VigilanceAI inference API",
    version="0.1.0",
    description="Authenticated computer-vision inference and alert bridge for VigilanceAI.",
    lifespan=lifespan,
    docs_url="/docs" if settings.log_level == "DEBUG" else None,
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
    max_age=600,
)


@app.middleware("http")
async def request_safety_headers(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            upload_limit = settings.max_upload_bytes + 1_048_576
            if int(content_length) > upload_limit:
                return JSONResponse(status_code=413, content={"detail": "Request body exceeds the configured upload limit."})
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(health.router)
app.include_router(cameras.router)
app.include_router(detection.router)
app.include_router(alerts.router)
app.include_router(zones.router)
app.include_router(staff.router)


@app.get("/")
async def root() -> dict[str, str]:
    return {"service": "VigilanceAI inference API", "health": "/health"}
