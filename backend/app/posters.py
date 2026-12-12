from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from PIL import Image, ImageOps
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.auth.tokens import require_admin
from app.database import get_session
from app.models import Event, EventPoster

router = APIRouter(tags=["posters"])
MAX_BYTES = 5 * 1024 * 1024
FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}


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


def store_poster(session: Session, event: Event, content: bytes) -> None:
    statement = insert(EventPoster).values(event_id=event.id, image_data=content)
    session.execute(statement.on_conflict_do_update(
        index_elements=[EventPoster.event_id], set_={"image_data": statement.excluded.image_data}
    ))
    event.poster_url = f"/api/public/events/{event.id}/poster?v={uuid4()}"


def change_poster(session: Session, event_id: UUID, content: bytes | None) -> str | None:
    # Read the previous URL under the same writer lock as deletion and replacement.
    session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    event = session.get(Event, str(event_id))
    if event is None:
        raise HTTPException(404, "Event not found.")
    if event.cancelled_at is not None or event.starts_at <= datetime.now(timezone.utc).replace(tzinfo=None):
        raise HTTPException(409, "Only upcoming active events can have their poster changed.")

    if content is None:
        session.execute(delete(EventPoster).where(EventPoster.event_id == event.id))
        event.poster_url = None
    else:
        store_poster(session, event, content)
    session.commit()
    return event.poster_url


@router.post("/api/events/{event_id}/poster", dependencies=[Depends(require_admin)])
def upload_poster(
    event_id: UUID, poster: UploadFile, session: Annotated[Session, Depends(get_session)]
) -> dict[str, str]:
    url = change_poster(session, event_id, prepare_poster(poster))
    return {"event_id": str(event_id), "poster_url": url}


@router.delete("/api/events/{event_id}/poster", status_code=204, dependencies=[Depends(require_admin)])
def delete_poster(event_id: UUID, session: Annotated[Session, Depends(get_session)]) -> None:
    change_poster(session, event_id, None)


@router.get("/api/public/events/{event_id}/poster", response_class=Response)
def get_poster(
    event_id: UUID, session: Annotated[Session, Depends(get_session)], v: UUID | None = None
) -> Response:
    # Cancelled events remain visible in booking history.
    query = select(EventPoster.image_data).where(EventPoster.event_id == str(event_id))
    if v is not None:
        query = query.join(Event).where(Event.poster_url == f"/api/public/events/{event_id}/poster?v={v}")
    content = session.scalar(query)
    if content is None:
        raise HTTPException(404, "Poster not found.")
    return Response(content, media_type="image/webp", headers={"Cache-Control": "no-cache"})
