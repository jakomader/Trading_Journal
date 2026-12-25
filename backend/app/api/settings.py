"""Глобальные настройки, шаблоны заметок, курс USD/RUB."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Account, Trade
from ..schemas import SettingsIn, TemplateIn
from ..services import fx
from ..services import settings as settings_svc
from ..services import trades as trades_svc
from .deps import SessionDep

router = APIRouter(prefix="/api", tags=["Настройки"])


@router.get("/settings")
def get_settings(session: Session = SessionDep):
    return {
        **settings_svc.get_all(session),
        "note_types": settings_svc.NOTE_TYPES,
        "template_types": {**settings_svc.NOTE_TYPES, **settings_svc.TEMPLATE_TYPES},
        "account_defaults": settings_svc.ACCOUNT_DEFAULTS,
        "account_statuses": settings_svc.ACCOUNT_STATUSES,
        "attr_kinds": settings_svc.ATTR_KINDS,
        "note_bias": settings_svc.NOTE_BIAS,
    }


@router.put("/settings")
def put_settings(data: SettingsIn, session: Session = SessionDep):
    settings_svc.update(session, data.model_dump(exclude_none=True))
    return get_settings(session)


@router.get("/templates")
def get_templates(session: Session = SessionDep):
    return settings_svc.get_templates(session)


@router.put("/templates/{note_type}")
def put_template(note_type: str, data: TemplateIn, session: Session = SessionDep):
    if note_type not in settings_svc.NOTE_TYPES and note_type not in settings_svc.TEMPLATE_TYPES:
        raise HTTPException(404, "Неизвестный тип шаблона")
    settings_svc.set_template(session, note_type, data.content_html)
    return {"type": note_type, "content_html": data.content_html}


@router.delete("/templates/{note_type}")
def reset_template(note_type: str, session: Session = SessionDep):
    from ..models import NoteTemplate

    row = session.get(NoteTemplate, note_type)
    if row:
        session.delete(row)
        session.commit()
    return {"type": note_type, "content_html": settings_svc.DEFAULT_TEMPLATES.get(note_type, "")}


@router.get("/fx/usd")
def usd_rate(on: date | None = None, session: Session = SessionDep):
    """Курс USD/RUB ЦБ на дату (по умолчанию - сегодня)."""
    default_rate = float(settings_svc.get_all(session)["default_usd_rate"])
    res = (
        fx.get_usd_rate(session, on, default_rate)
        if on
        else fx.current_usd_rate(session, default_rate)
    )
    session.commit()
    return {
        "date": on or date.today(),
        "rate": res.rate,
        "source": res.source,
        "cbr_date": res.cbr_date,
        "warning": res.warning,
    }


@router.post("/fx/refresh")
def refresh_rates(session: Session = SessionDep):
    """Перезапросить курс ЦБ для сделок, где был взят курс по умолчанию из-за недоступности ЦБ."""
    default_rate = float(settings_svc.get_all(session)["default_usd_rate"])
    trades = (
        session.scalars(
            select(Trade).where(Trade.fx_source == "default", Trade.fx_rate_manual.is_(None))
        )
        .unique()
        .all()
    )
    if trades:
        days = [t.entry_at.date() for t in trades]
        try:
            fx.sync_range(session, min(days), max(days))
        except Exception as exc:
            session.rollback()
            return {
                "updated": 0,
                "remaining": len(trades),
                "warning": f"ЦБ недоступен ({type(exc).__name__})",
            }
    updated = 0
    for trade in trades:
        acc = session.get(Account, trade.account_id)
        trades_svc.resolve_fx(session, trade, acc, default_rate)
        updated += trade.fx_source == "cbr"
    session.commit()
    return {"updated": updated, "remaining": len(trades) - updated, "warning": None}
