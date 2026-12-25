"""Скриншоты сделок и картинки заметок."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ..models import Media, Note, Trade
from ..schemas import MediaLinkIn, MediaUpdate, ReorderIn
from ..services import media as media_svc
from ..services.trades import media_out
from .deps import SessionDep

router = APIRouter(prefix="/api/media", tags=["Медиа"])


def _check_owner(session: Session, trade_id: int | None, note_id: int | None) -> None:
    if trade_id and session.get(Trade, trade_id) is None:
        raise HTTPException(404, "Сделка не найдена")
    if note_id and session.get(Note, note_id) is None:
        raise HTTPException(404, "Заметка не найдена")


@router.post("/upload", status_code=201)
async def upload(
    files: list[UploadFile] = File(...),
    trade_id: int | None = Form(default=None),
    note_id: int | None = Form(default=None),
    kind: str = Form(default="other"),
    caption: str | None = Form(default=None),
    session: Session = SessionDep,
):
    _check_owner(session, trade_id, note_id)
    if kind not in ("entry", "exit", "htf", "other", "note"):
        raise HTTPException(422, "Неизвестный тип скриншота")
    out = []
    for f in files:
        try:
            media = media_svc.add_image(
                session,
                await f.read(),
                trade_id=trade_id,
                note_id=note_id,
                kind=kind,
                caption=caption,
            )
        except media_svc.MediaError as exc:
            session.rollback()
            raise HTTPException(422, f"{f.filename}: {exc}") from None
        out.append(media_out(media))
    session.commit()
    return out


@router.post("/link", status_code=201)
def add_link(data: MediaLinkIn, session: Session = SessionDep):
    _check_owner(session, data.trade_id, data.note_id)
    try:
        media, warning = media_svc.add_link(
            session,
            data.url,
            trade_id=data.trade_id,
            note_id=data.note_id,
            kind=data.kind,
            caption=data.caption,
        )
    except media_svc.MediaError as exc:
        raise HTTPException(422, str(exc)) from None
    session.commit()
    return {**media_out(media), "warning": warning}


@router.post("/{media_id}/refetch")
def refetch(media_id: int, session: Session = SessionDep):
    """Повторить загрузку превью для сохранённой ссылки."""
    media = session.get(Media, media_id)
    if media is None or not media.source_url:
        raise HTTPException(404, "Ссылка не найдена")
    new, warning = media_svc.add_link(
        session,
        media.source_url,
        trade_id=media.trade_id,
        note_id=media.note_id,
        kind=media.kind,
        caption=media.caption,
    )
    if new.link_only:
        session.rollback()
        return {**media_out(media), "warning": warning}
    new.position = media.position
    session.delete(media)
    session.commit()
    return media_out(new)


@router.put("/{media_id}")
def update_media(media_id: int, data: MediaUpdate, session: Session = SessionDep):
    media = session.get(Media, media_id)
    if media is None:
        raise HTTPException(404, "Скриншот не найден")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(media, k, v)
    session.commit()
    return media_out(media)


@router.post("/reorder")
def reorder(data: ReorderIn, session: Session = SessionDep):
    for pos, mid in enumerate(data.ids, start=1):
        media = session.get(Media, mid)
        if media is not None:
            media.position = pos
    session.commit()
    return {"ok": True}


@router.delete("/{media_id}", status_code=204)
def delete_media(media_id: int, session: Session = SessionDep):
    media = session.get(Media, media_id)
    if media is None:
        raise HTTPException(404, "Скриншот не найден")
    media_svc.delete_files(media)
    session.delete(media)
    session.commit()
