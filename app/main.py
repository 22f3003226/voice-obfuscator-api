

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.core.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  [%(name)s]  %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🚀 %s v1.0.0 — service is ready", settings.APP_NAME)
    yield
    logger.info("🛑 %s — shutting down gracefully", settings.APP_NAME)

app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "Sanitises customer call recordings by applying multi-stage voice "
        "obfuscation to prevent voiceprint extraction, speaker-embedding reuse, "
        "and deepfake / TTS cloning."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.include_router(router)

@app.exception_handler(HTTPException)
async def custom_http_exception_handler(request: Request, exc: HTTPException):
    logger.warning("HTTP %d on %s %s — %s", exc.status_code, request.method, request.url.path, exc.detail)
    return await http_exception_handler(request, exc)

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception on %s %s: %s", request.method, request.url.path, exc, exc_info=True)
    return JSONResponse(status_code=500, content={"detail": "An unexpected internal server error occurred."})

