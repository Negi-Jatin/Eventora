import logging
import os
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from app.auth.tokens import require_admin
from app.database import get_session
from app.models import Event

router = APIRouter(tags=["posters"])
logger = logging.getLogger(__name__)
MAX_BYTES = 5 * 1024 * 1024
FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
URL_PREFIX = "/uploads/events/"


def poster_directory() -> Path:
    return Path(os.getenv("EVENT_POSTER_DIR", Path(__file__).resolve().parents[1] / "uploads/events"))


def remove_file(url: str | None) -> None:
    if not url or not url.startswith(URL_PREFIX):
        return
    filename = url.removeprefix(URL_PREFIX)
    if Path(filename).name != filename or not filename.endswith(".webp"):
        return
    try:
        (poster_directory() / filename).unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove obsolete poster %s", filename)


def prepare_poster(poster: UploadFile) -> bytes:
    expected = FORMATS.get(Path(poster.filename or "").suffix.lower())
    if not expected:
        raise HTTPException(415, "Use a JPEG, PNG or WebP file.")
    if poster.size is not None and poster.size > MAX_BYTES:
        raise HTTPException(413, "Poster exceeds 5 MiB.")
    data = poster.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Poster exceeds 5 MiB.")
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.format != expected:
                raise HTTPException(415, "Image format does not match its extension.")
            if max(image.size) > 8192 or image.width * image.height > 20_000_000:
                raise HTTPException(422, "Poster dimensions are too large.")
            if getattr(image, "is_animated", False):
                raise HTTPException(422, "Upload a still poster.")
            image.load()
            oriented = ImageOps.exif_transpose(image)
            oriented.thumbnail((1200, 1600), Image.Resampling.LANCZOS)
            output = BytesIO()
            oriented.save(output, format="WEBP", quality=85)
            return output.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise HTTPException(422, "Invalid or damaged poster.") from error


def change_poster(session: Session, event_id: UUID, content: bytes | None) -> str | None:
    # Read the previous URL under the same writer lock as deletion and replacement.
    session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    event = session.get(Event, str(event_id))
    if event is None:
        raise HTTPException(404, "Event not found.")
    if event.cancelled_at is not None or event.starts_at <= datetime.now(timezone.utc).replace(tzinfo=None):
        raise HTTPException(409, "Only upcoming active events can have their poster changed.")

    previous = event.poster_url
    new_url = None
    if content is not None:
        filename = f"{uuid4()}.webp"
        folder = poster_directory()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / filename).open("xb") as target:
                new_url = URL_PREFIX + filename
                target.write(content)
        except OSError as error:
            remove_file(new_url)
            raise HTTPException(503, "Poster storage is temporarily unavailable.") from error
    event.poster_url = new_url
    try:
        session.commit()
    except Exception:
        session.rollback()
        remove_file(new_url)
        raise
    remove_file(previous)
    return new_url


@router.post("/api/events/{event_id}/poster", dependencies=[Depends(require_admin)])
def upload_poster(
    event_id: UUID, poster: UploadFile, session: Annotated[Session, Depends(get_session)]
) -> dict[str, str]:
    url = change_poster(session, event_id, prepare_poster(poster))
    return {"event_id": str(event_id), "poster_url": url}


@router.delete("/api/events/{event_id}/poster", status_code=204, dependencies=[Depends(require_admin)])
def delete_poster(event_id: UUID, session: Annotated[Session, Depends(get_session)]) -> None:
    change_poster(session, event_id, None)


@router.get("/uploads/events/{poster_id}.webp", response_class=Response)
def get_poster(poster_id: UUID) -> Response:
    try:
        content = (poster_directory() / f"{poster_id}.webp").read_bytes()
    except FileNotFoundError as error:
        raise HTTPException(404, "Poster not found.") from error
    except OSError as error:
        raise HTTPException(503, "Poster storage is temporarily unavailable.") from error
    return Response(content, media_type="image/webp")
