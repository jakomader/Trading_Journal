"""Картинки: сохранение в data/media, сжатие, миниатюры, превью снимков TradingView."""

from __future__ import annotations

import io
import re
import uuid
from datetime import datetime
from pathlib import Path

import httpx
from PIL import Image, ImageOps
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config
from ..models import Media

MAX_SIDE = 3840  # 4K - больше для скриншотов не нужно
THUMB_SIDE = 480
WEBP_QUALITY = 90  # визуально без потерь для скриншотов графиков
THUMB_QUALITY = 80
MAX_UPLOAD = 40 * 1024 * 1024

TV_SNAPSHOT_RE = re.compile(
    r"https?://(?:[a-z]{2,3}\.)?(?:www\.)?tradingview\.com/x/([A-Za-z0-9]{6,12})/?", re.I
)
TV_S3_RE = re.compile(
    r"https?://s3\.tradingview\.com/snapshots/[a-z0-9]/([A-Za-z0-9]{6,12})\.png", re.I
)
IMAGE_URL_RE = re.compile(r"^https?://\S+\.(png|jpe?g|webp|gif)(\?\S*)?$", re.I)


class MediaError(ValueError):
    pass


def tradingview_image_url(url: str) -> str | None:
    """Ссылка «Сделать снимок → Скопировать ссылку» TradingView → прямая ссылка на PNG.
    Формат (проверено 10.2026): https://www.tradingview.com/x/AbCd1234/ →
    https://s3.tradingview.com/snapshots/a/AbCd1234.png (папка - первая буква id в нижнем регистре)."""
    match = TV_SNAPSHOT_RE.match(url.strip()) or TV_S3_RE.match(url.strip())
    if not match:
        return None
    sid = match.group(1)
    return f"https://s3.tradingview.com/snapshots/{sid[0].lower()}/{sid}.png"


def _tv_og_image(url: str) -> str | None:
    """Запасной путь: взять og:image со страницы снимка."""
    resp = httpx.get(url, timeout=6.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
    match = re.search(
        r'property="og:image"\s+content="([^"]+)"|og:image"\s*content="([^"]+)"', resp.text
    )
    return (match.group(1) or match.group(2)) if match else None


def _save_image(data: bytes) -> tuple[str, str, int, int]:
    """Сжать и сохранить картинку и миниатюру. Возвращает (путь, путь миниатюры, ширина, высота)
    относительно data/media."""
    if len(data) > MAX_UPLOAD:
        raise MediaError("Файл больше 40 МБ")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:
        raise MediaError("Файл не является изображением") from exc
    img = ImageOps.exif_transpose(img)
    is_anim = getattr(img, "is_animated", False)
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "A" in img.getbands() or img.mode == "P" else "RGB")
    if max(img.size) > MAX_SIDE:
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)

    sub = datetime.now().strftime("%Y/%m")
    name = uuid.uuid4().hex
    (config.MEDIA_DIR / sub).mkdir(parents=True, exist_ok=True)
    (config.THUMBS_DIR / sub).mkdir(parents=True, exist_ok=True)

    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=WEBP_QUALITY, method=6)
    rel = f"{sub}/{name}.webp"
    if is_anim or len(buf.getvalue()) >= len(data):
        # WebP не выиграл (или анимация) - оставляем исходный файл
        ext = (Image.open(io.BytesIO(data)).format or "png").lower().replace("jpeg", "jpg")
        rel = f"{sub}/{name}.{ext}"
        (config.MEDIA_DIR / rel).write_bytes(data)
    else:
        (config.MEDIA_DIR / rel).write_bytes(buf.getvalue())

    thumb = img.copy()
    thumb.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.LANCZOS)
    thumb_rel = f"thumbs/{sub}/{name}.webp"
    thumb.save(config.MEDIA_DIR / thumb_rel, "WEBP", quality=THUMB_QUALITY, method=6)
    return rel, thumb_rel, img.width, img.height


def _next_position(session: Session, trade_id: int | None, note_id: int | None) -> int:
    query = select(func.max(Media.position))
    query = (
        query.where(Media.trade_id == trade_id)
        if trade_id
        else query.where(Media.note_id == note_id)
    )
    return (session.scalar(query) or 0) + 1


def add_image(
    session: Session,
    data: bytes,
    *,
    trade_id=None,
    note_id=None,
    kind="other",
    caption=None,
    source_url=None,
) -> Media:
    rel, thumb, w, h = _save_image(data)
    media = Media(
        trade_id=trade_id,
        note_id=note_id,
        kind=kind,
        caption=caption,
        file_path=rel,
        thumb_path=thumb,
        width=w,
        height=h,
        source_url=source_url,
        link_only=False,
        position=_next_position(session, trade_id, note_id),
    )
    session.add(media)
    session.flush()
    return media


def add_link_only(
    session: Session, url: str, *, trade_id=None, note_id=None, kind="other", caption=None
) -> Media:
    media = Media(
        trade_id=trade_id,
        note_id=note_id,
        kind=kind,
        caption=caption,
        source_url=url.strip(),
        link_only=True,
        position=_next_position(session, trade_id, note_id),
    )
    session.add(media)
    session.flush()
    return media


def add_link(
    session: Session, url: str, *, trade_id=None, note_id=None, kind="other", caption=None
) -> tuple[Media, str | None]:
    """Ссылка на картинку/снимок TradingView: пытаемся скачать превью, иначе храним как ссылку."""
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        raise MediaError("Нужна ссылка http(s)")
    img_url = tradingview_image_url(url) or (url if IMAGE_URL_RE.match(url) else None)
    warning = None
    candidates = [img_url] if img_url else []
    try:
        if not candidates and "tradingview.com" in url:
            og_image = _tv_og_image(url)
            candidates = [og_image] if og_image else []
        for cand in candidates:
            resp = httpx.get(
                cand, timeout=8.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}
            )
            if resp.status_code == 200 and resp.headers.get("content-type", "").startswith(
                "image/"
            ):
                media = add_image(
                    session,
                    resp.content,
                    trade_id=trade_id,
                    note_id=note_id,
                    kind=kind,
                    caption=caption,
                    source_url=url,
                )
                return media, None
        if "tradingview.com/x/" in url and candidates:
            og_image = _tv_og_image(url)
            if og_image and og_image not in candidates:
                resp = httpx.get(og_image, timeout=8.0, headers={"User-Agent": "Mozilla/5.0"})
                if resp.status_code == 200:
                    media = add_image(
                        session,
                        resp.content,
                        trade_id=trade_id,
                        note_id=note_id,
                        kind=kind,
                        caption=caption,
                        source_url=url,
                    )
                    return media, None
        warning = "Превью получить не удалось — сохранена ссылка"
    except Exception as exc:
        warning = f"Превью недоступно ({type(exc).__name__}) — сохранена ссылка"
    return add_link_only(
        session, url, trade_id=trade_id, note_id=note_id, kind=kind, caption=caption
    ), warning


def delete_files(media: Media) -> None:
    for rel in (media.file_path, media.thumb_path):
        if rel:
            path = (config.MEDIA_DIR / rel).resolve()
            if config.MEDIA_DIR.resolve() in path.parents and path.exists():
                path.unlink()


def media_path(rel: str) -> Path:
    return config.MEDIA_DIR / rel
