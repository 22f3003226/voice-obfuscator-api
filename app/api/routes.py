

import logging
import os
import tempfile

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.core.config import settings
from app.services.obfuscator import VoiceObfuscator

logger = logging.getLogger(__name__)

router = APIRouter()
obfuscator = VoiceObfuscator(settings.SAMPLE_RATE)

ALLOWED_EXTENSIONS: set[str] = {".wav", ".mp3"}
MAX_FILE_SIZE_BYTES: int = settings.MAX_FILE_SIZE_MB * 1024 * 1024


def _cleanup_files(*paths: str) -> None:
    # deletes temp files after the response has been sent (called via BackgroundTasks)
    for path in paths:
        try:
            if path and os.path.exists(path):
                os.remove(path)
                logger.debug("Cleaned up temp file: %s", path)
        except OSError as exc:
            logger.warning("Could not remove temp file %s: %s", path, exc)


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.post("/obfuscate")
async def obfuscate_audio(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):

    filename: str = file.filename or ""
    ext: str = os.path.splitext(filename)[1].lower()

    if ext not in ALLOWED_EXTENSIONS:
        logger.warning("Rejected upload with unsupported extension: '%s'", ext)
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file type '{ext}'. "
                f"Accepted formats: {sorted(ALLOWED_EXTENSIONS)}"
            ),
        )

    contents: bytes = await file.read()
    file_size = len(contents)

    if file_size == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if file_size > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"File size ({file_size / 1_048_576:.1f} MB) exceeds the "
                f"{settings.MAX_FILE_SIZE_MB} MB limit."
            ),
        )

    logger.info(
        "Received upload: name=%s, size=%.2f KB",
        filename,
        file_size / 1024,
    )

    input_path: str = ""
    try:
        input_fd, input_path = tempfile.mkstemp(suffix=ext)
        with os.fdopen(input_fd, "wb") as fh:
            fh.write(contents)
    except OSError as exc:
        logger.error("Failed to write uploaded file to disk: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="Server could not save the uploaded file.",
        ) from exc

    output_path: str = ""
    try:
        output_path = obfuscator.process_audio(input_path)
    except ValueError as exc:
        # Corrupt or unreadable audio
        logger.warning("Audio load error for %s: %s", filename, exc)
        _cleanup_files(input_path)
        raise HTTPException(
            status_code=400,
            detail=f"Could not process audio: {exc}",
        ) from exc
    except Exception as exc:
        logger.error("Obfuscation pipeline failed for %s: %s", filename, exc, exc_info=True)
        _cleanup_files(input_path)
        raise HTTPException(
            status_code=500,
            detail="Audio obfuscation failed due to an internal error.",
        ) from exc

    background_tasks.add_task(_cleanup_files, input_path, output_path)

    logger.info("Returning obfuscated audio for upload: %s", filename)
    return FileResponse(
        path=output_path,
        media_type="audio/wav",
        filename="obfuscated.wav",
    )

