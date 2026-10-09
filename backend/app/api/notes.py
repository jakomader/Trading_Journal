"""Заметки, разборы периодов и поиск."""
from __future__ import annotations

import html
import re

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc
from ..models import Note, Trade
from ..schemas import NoteIn
from ..services import settings as settings_svc, trades as trades_svc
from .deps import SessionDep

router = APIRouter(prefix="/api", tags=["Заметки"])


def html_to_text(s: str) -> str:
    """HTML заметки → читаемый текст: строки без лишних пробелов, пункты списков с «•»."""
    s = re.sub(r"<li[^>]*>", "\n• ", s or "", flags=re.I)
    s = re.sub(r"<(br|/p|/h\d|/li|/ul|/ol|/blockquote)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    lines = [re.sub(r"[ \t\u00a0]+", " ", x).strip() for x in html.unescape(s).splitlines()]
    out: list[str] = []
    for line in lines:
        if line in ("", "•") and (not out or out[-1] == ""):
            continue
        out.append("" if line == "•" else line)
    return "\n".join(out).strip()


def note_out(n: Note, full: bool = True) -> dict:
    last_used = max((t.entry_at for t in n.trades), default=None)
    out = {
        "id": n.id,
        "type": n.type,
        "type_name": settings_svc.NOTE_TYPES.get(n.type, n.type),
        "title": n.title,
        "period_start": n.period_start,
        "period_end": n.period_end,
        "tags": [t.name for t in n.tags],
        "trade_ids": [t.id for t in n.trades],
        "created_at": n.created_at,
        "updated_at": n.updated_at,
        "excerpt": n.content_text[:240],
        "bias": n.bias,
        "instrument": trades_svc.instrument_out(n.instrument),
        "archived": n.archived,
        # Как Popularity / Latest Usage в Notion: сколько сделок ссылается и когда последний раз
        "popularity": len(n.trades),
        "last_used": last_used,
    }
    out["void_reason"] = n.void_reason
    if full:
        out["content_html"] = n.content_html
    return out


def plan_stats(session: Session, n: Note) -> dict:
    """Сделки плана: результат в R и сколько из них по нарративу (bias) и против него."""
    items, cache = [], {}
    for t in sorted(n.trades, key=lambda t: t.entry_at):
        if t.account_id not in cache:
            cache[t.account_id] = trades_svc.account_ledger(session, t.account)
        row = cache[t.account_id].by_id.get(t.id)
        side = None
        if n.bias in ("bullish", "bearish"):
            side = "with" if (n.bias == "bullish") == (t.direction == "long") else "against"
        items.append({"id": t.id, "label": f"{t.instrument.symbol if t.instrument else '—'} · {t.entry_at:%d.%m %H:%M}",
                      "direction": t.direction, "status": t.status, "r": row.r if row else None, "side": side})
    closed = [x for x in items if x["r"] is not None]
    def group(xs):
        return {"trades": len(xs), "sum_r": sum(x["r"] for x in xs), "wins": sum(1 for x in xs if x["r"] > 0)}
    return {"trades": items, "closed": group(closed), "with": group([x for x in closed if x["side"] == "with"]),
            "against": group([x for x in closed if x["side"] == "against"])}


@router.get("/notes")
def list_notes(type: str | None = None, tag: str | None = None, q: str | None = None, archived: bool = False,
               sort: str = "date", session: Session = SessionDep):
    notes = session.scalars(select(Note).order_by(Note.period_start.desc().nulls_last(), Note.updated_at.desc())).all()
    notes = [n for n in notes if n.archived == archived]
    if type:
        notes = [n for n in notes if n.type == type]
    if tag:
        notes = [n for n in notes if tag in {t.name for t in n.tags}]
    if q:
        needle = q.casefold()
        notes = [n for n in notes if needle in n.title.casefold() or needle in n.content_text.casefold()]
    out = [note_out(n, full=False) for n in notes]
    if sort == "popularity":
        out.sort(key=lambda x: (x["popularity"], x["last_used"] or x["updated_at"]), reverse=True)
    return out


def _apply(session: Session, n: Note, data: NoteIn) -> None:
    n.type = data.type
    n.title = data.title.strip()
    n.period_start = data.period_start
    n.period_end = data.period_end
    if data.period_start and not data.period_end:
        kind = {"plan_day": "day", "plan_week": "week", "review_month": "month", "review_quarter": "quarter"}.get(
            data.type)
        if kind:
            n.period_start, n.period_end = calc.period_bounds(kind, data.period_start)
    n.content_html = data.content_html
    n.content_text = html_to_text(data.content_html)
    n.tags = trades_svc.tags_by_names(session, data.tags)
    n.bias = data.bias
    n.instrument_id = data.instrument_id
    n.archived = data.archived
    n.void_reason = (data.void_reason or "").strip() or None
    n.trades = list(session.scalars(select(Trade).where(Trade.id.in_(data.trade_ids)))) if data.trade_ids else []


@router.post("/notes", status_code=201)
def create_note(data: NoteIn, session: Session = SessionDep):
    n = Note()
    _apply(session, n, data)
    session.add(n)
    session.commit()
    return note_out(n)


@router.get("/notes/{note_id}")
def get_note(note_id: int, session: Session = SessionDep):
    n = session.get(Note, note_id)
    if n is None:
        raise HTTPException(404, "Заметка не найдена")
    return {**note_out(n), "plan": plan_stats(session, n) if n.trades else None}


@router.put("/notes/{note_id}")
def update_note(note_id: int, data: NoteIn, session: Session = SessionDep):
    n = session.get(Note, note_id)
    if n is None:
        raise HTTPException(404, "Заметка не найдена")
    _apply(session, n, data)
    session.commit()
    return note_out(n)


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int, session: Session = SessionDep):
    n = session.get(Note, note_id)
    if n is None:
        raise HTTPException(404, "Заметка не найдена")
    session.delete(n)
    session.commit()


def _snippet(text: str, needle: str, width: int = 80) -> str:
    i = text.casefold().find(needle)
    if i < 0:
        return text[: width * 2]
    start = max(0, i - width)
    return ("…" if start else "") + text[start: i + len(needle) + width] + ("…" if i + width < len(text) else "")


@router.get("/search")
def search(q: str = "", tag: str | None = None, session: Session = SessionDep):
    """Поиск по тексту заметок и комментариям сделок, фильтр по тегу."""
    needle = q.strip().casefold()
    notes = []
    for n in session.scalars(select(Note)).all():
        if tag and tag not in {t.name for t in n.tags}:
            continue
        if needle and needle not in n.title.casefold() and needle not in n.content_text.casefold():
            continue
        if not needle and not tag:
            continue
        notes.append({**note_out(n, full=False), "snippet": _snippet(n.content_text, needle) if needle else ""})
    trades = []
    for t in session.scalars(select(Trade).order_by(Trade.entry_at.desc())).unique().all():
        if tag and tag not in {x.name for x in t.tags}:
            continue
        hay = " ".join(filter(None, [t.comment, t.instrument.symbol if t.instrument else None,
                                     t.setup.name if t.setup else None]))
        if needle and needle not in hay.casefold():
            continue
        if not needle and not tag:
            continue
        trades.append({
            "id": t.id, "entry_at": t.entry_at, "instrument": t.instrument.symbol if t.instrument else None,
            "account": trades_svc.account_brief(t.account), "direction": t.direction,
            "snippet": _snippet(t.comment or "", needle) if needle else (t.comment or "")[:160],
            "tags": [x.name for x in t.tags],
        })
    return {"notes": notes[:200], "trades": trades[:200]}
