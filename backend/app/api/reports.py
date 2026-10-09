"""Отчёты месяца/квартала, полка периодов, год по дням, карточки дня/недели, статистика в R, поиск по тексту."""
from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, discipline, rstats
from ..models import Note, PeriodReport, ReviewCard, Tag, Trade
from ..services import share as share_svc
from ..services import trades as trades_svc
from .deps import Scope, SessionDep, ledger_for, scope

router = APIRouter(prefix="/api", tags=["Отчёты"])

KINDS = ("month", "quarter")
CARD_KINDS = ("day", "week")
CARD_TEXT = ("process_grade", "opportunity", "focus", "process", "went_well", "errors", "best_trade", "lesson", "focus_progress", "pnl")


def _kinds(session: Session) -> dict:
    return {t.name: t.kind for t in session.scalars(select(Tag))}


def _in(rows, start: date, end: date):
    return [r for r in rows if start <= r.day <= end]


def _cards(session: Session, start: date, end: date) -> list[ReviewCard]:
    return list(session.scalars(select(ReviewCard).where(ReviewCard.kind == "day", ReviewCard.start.between(start, end))))


def _brief(kind: str, start: date, rows, others, session: Session) -> dict:
    end = calc.period_bounds(kind, start)[1]
    pr = _in(rows, start, end)
    wins = sum(1 for r in pr if r.outcome == calc.WIN)
    losses = sum(1 for r in pr if r.outcome == calc.LOSS)
    days_traded = {r.day for r in pr}
    written = {c.start for c in _cards(session, start, end) if c.start in days_traded}
    rep = session.scalar(select(PeriodReport).where(PeriodReport.kind == kind, PeriodReport.start == start))
    return {
        "kind": kind, "start": start, "end": end, "label": calc.period_label(kind, start),
        "running": start <= date.today() <= end, "trades": len(pr), "wins": wins, "losses": losses,
        "be": len(pr) - wins - losses, "open": sum(1 for t in others if t.status == "open" and start <= t.entry_at.date() <= end),
        "win_rate": calc._safe_div(wins, wins + losses), "sum_r": sum(r.r for r in pr), "ev": calc._avg([r.r for r in pr]),
        "pnl": sum(r.net_base for r in pr), "path": rstats.path(pr), "trading_days": len(days_traded),
        "cards": len(written), "has_conclusions": bool(rep and rep.conclusions_text.strip()),
    }


@router.get("/stats/r")
def stats_r(sc: Scope = Depends(scope), f: trades_svc.Filters = Depends(trades_svc.filters_from_query),
            session: Session = SessionDep):
    ledger = ledger_for(session, sc)
    rows = trades_svc.apply_filters(ledger, f)
    return {"currency": ledger.currency, "headline": rstats.headline(rows, ledger.trades, _kinds(session)),
            "distribution": rstats.distribution(rows), "bars": rstats.bars(rows[-300:]),
            "weekday": rstats.by_weekday(rows), "breakeven": rstats.breakeven_effect(rows, ledger.trades)}


@router.get("/reports/shelf")
def shelf(sc: Scope = Depends(scope), session: Session = SessionDep):
    """Каждый квартал и месяц с первой закрытой сделки — с цифрами, построен отчёт или нет."""
    ledger = ledger_for(session, sc)
    rows, others = ledger.rows, ledger.others
    if not rows and not others:
        return {"currency": ledger.currency, "years": []}
    first = min([r.day for r in rows] + [t.entry_at.date() for t in others])
    years = []
    for y in range(date.today().year, first.year - 1, -1):
        quarters = []
        for q in (4, 3, 2, 1):
            qs = date(y, 3 * q - 2, 1)
            if qs > date.today() or calc.period_bounds("quarter", qs)[1] < first:
                continue
            months = [_brief("month", date(y, m, 1), rows, others, session) for m in range(3 * q, 3 * q - 3, -1)
                      if date(y, m, 1) <= date.today() and calc.month_end(date(y, m, 1)) >= first]
            quarters.append({**_brief("quarter", qs, rows, others, session), "months": months})
        years.append({"year": y, "quarters": quarters})
    return {"currency": ledger.currency, "years": years}


@router.get("/reports/days")
def year_days(year: int, sc: Scope = Depends(scope), session: Session = SessionDep):
    ledger = ledger_for(session, sc)
    return {"year": year, "currency": ledger.currency,
            "days": rstats.days(_in(ledger.rows, date(year, 1, 1), date(year, 12, 31)))}


def _prev(kind: str, start: date) -> date:
    m = start.month - (1 if kind == "month" else 3)
    return date(start.year - (m < 1), (m - 1) % 12 + 1, 1)


@router.get("/reports/{kind}/{start}")
def report(kind: str, start: date, sc: Scope = Depends(scope), session: Session = SessionDep):
    if kind not in KINDS:
        raise HTTPException(404, "Неизвестный период")
    start = calc.period_bounds(kind, start)[0]
    end = calc.period_bounds(kind, start)[1]
    ledger = ledger_for(session, sc)
    kinds = _kinds(session)
    pr = _in(ledger.rows, start, end)
    ps = _prev(kind, start)
    prev = _in(ledger.rows, ps, calc.period_bounds(kind, ps)[1])
    cards = _cards(session, start, end)
    rep = session.scalar(select(PeriodReport).where(PeriodReport.kind == kind, PeriodReport.start == start))
    months = [date(start.year, m, 1) for m in range(start.month, start.month + (3 if kind == "quarter" else 1))]
    return {
        "kind": kind, "start": start, "end": end, "label": calc.period_label(kind, start),
        "prev_label": calc.period_label(kind, ps), "currency": ledger.currency,
        "current": rstats.headline(pr, ledger.trades, kinds), "previous": rstats.headline(prev, ledger.trades, kinds),
        "bars": rstats.bars(pr), "distribution": rstats.distribution(pr), "days": rstats.days(pr), "months": months,
        "rules": discipline.checklist_stats(pr, ledger.trades), "mistakes": discipline.mistakes(pr, kinds),
        "trading_days": len({r.day for r in pr}), "cards_written": len({c.start for c in cards} & {r.day for r in pr}),
        "card_errors": [{"date": c.start, "text": c.data.get("errors")} for c in sorted(cards, key=lambda c: c.start)
                        if (c.data or {}).get("errors")],
        "conclusions_html": rep.conclusions_html if rep else "",
    }


class ConclusionsIn(BaseModel):
    html: str = ""


@router.put("/reports/{kind}/{start}")
def save_conclusions(kind: str, start: date, data: ConclusionsIn, session: Session = SessionDep):
    if kind not in KINDS:
        raise HTTPException(404, "Неизвестный период")
    from .notes import html_to_text

    start = calc.period_bounds(kind, start)[0]
    rep = session.scalar(select(PeriodReport).where(PeriodReport.kind == kind, PeriodReport.start == start))
    if rep is None:
        rep = PeriodReport(kind=kind, start=start)
        session.add(rep)
    rep.conclusions_html, rep.conclusions_text = data.html, html_to_text(data.html)
    session.commit()
    return {"ok": True}


# --- Карточки дня и недели --------------------------------------------------------------------------------


@router.get("/cards")
def cards(kind: str | None = None, session: Session = SessionDep):
    q = select(ReviewCard).order_by(ReviewCard.start.desc())
    if kind:
        q = q.where(ReviewCard.kind == kind)
    return [{"kind": c.kind, "start": c.start, "label": calc.period_label(c.kind, c.start),
             "process_grade": (c.data or {}).get("process_grade"), "focus": (c.data or {}).get("focus"),
             "pnl": (c.data or {}).get("pnl")} for c in session.scalars(q.limit(400))]


@router.get("/cards/{kind}/{start}")
def card(kind: str, start: date, sc: Scope = Depends(scope), session: Session = SessionDep):
    if kind not in CARD_KINDS:
        raise HTTPException(404, "Неизвестная карточка")
    start, end = calc.period_bounds(kind, start)
    ledger = ledger_for(session, sc)
    pr = _in(ledger.rows, start, end)
    c = session.scalar(select(ReviewCard).where(ReviewCard.kind == kind, ReviewCard.start == start))
    trades = [{"id": r.id, "label": f"{r.trade.instrument or '—'} · {r.trade.entry_at:%d.%m %H:%M}", "setup": r.trade.setup,
               "r": r.r, "pnl": r.net_base, "outcome": r.outcome} for r in pr]
    return {"kind": kind, "start": start, "end": end, "label": calc.period_label(kind, start), "currency": ledger.currency,
            "exists": c is not None, "data": (c.data if c else {}) or {}, "trade_grades": (c.trade_grades if c else {}) or {},
            "trades": trades, "pnl_auto": sum(r.net_base for r in pr), "r_auto": sum(r.r for r in pr)}


class CardIn(BaseModel):
    data: dict[str, str | float | None] = {}
    trade_grades: dict[str, str] = {}


@router.put("/cards/{kind}/{start}")
def save_card(kind: str, start: date, body: CardIn, session: Session = SessionDep):
    if kind not in CARD_KINDS:
        raise HTTPException(404, "Неизвестная карточка")
    start = calc.period_bounds(kind, start)[0]
    c = session.scalar(select(ReviewCard).where(ReviewCard.kind == kind, ReviewCard.start == start))
    if c is None:
        c = ReviewCard(kind=kind, start=start)
        session.add(c)
    c.data = {k: v for k, v in body.data.items() if k in CARD_TEXT and v not in (None, "")}
    c.trade_grades = {k: v for k, v in body.trade_grades.items() if v} or None
    session.commit()
    return {"ok": True}


@router.delete("/cards/{kind}/{start}", status_code=204)
def delete_card(kind: str, start: date, session: Session = SessionDep):
    c = session.scalar(select(ReviewCard).where(ReviewCard.kind == kind, ReviewCard.start == calc.period_bounds(kind, start)[0]))
    if c is not None:
        session.delete(c)
        session.commit()


# --- Поиск по всему тексту ---------------------------------------------------------------------------------


def _snippet(text: str, needle: str, width: int = 70) -> str | None:
    i = text.casefold().find(needle)
    if i < 0:
        return None
    a, b = max(0, i - width), min(len(text), i + len(needle) + width)
    return ("…" if a else "") + re.sub(r"\s+", " ", text[a:b]).strip() + ("…" if b < len(text) else "")


@router.get("/search/all")
def search(q: str, session: Session = SessionDep):
    needle = q.strip().casefold()
    if len(needle) < 2:
        return {"items": []}
    out = []
    for t in session.scalars(select(Trade).order_by(Trade.entry_at.desc())).unique():
        parts = [("Комментарий", t.comment or ""), ("Разбор", t.review_text or ""),
                 *[("Обновление", u.text) for u in t.updates],
                 *[("Почему не выполнено", f"{k}: {v}") for k, v in (t.checklist_reasons or {}).items()],
                 ("Сетап", t.setup.name if t.setup else "")]
        for where, text in parts:
            snip = _snippet(text, needle)
            if snip:
                out.append({"type": "trade", "url": f"/trades/{t.id}", "date": t.entry_at,
                            "title": f"Сделка · {t.instrument.symbol if t.instrument else ''}", "where": where, "snippet": snip})
                break
    for n in session.scalars(select(Note).order_by(Note.updated_at.desc())).unique():
        snip = _snippet(n.title, needle) or _snippet(n.content_text or "", needle)
        if snip:
            out.append({"type": "note", "url": f"/notes/{n.id}", "date": n.updated_at, "title": n.title, "where": "Заметка", "snippet": snip})
    for c in session.scalars(select(ReviewCard).order_by(ReviewCard.start.desc())):
        text = " · ".join(str(v) for v in (c.data or {}).values() if v)
        snip = _snippet(text, needle)
        if snip:
            out.append({"type": "card", "url": f"/cards/{c.kind}/{c.start}", "date": c.start,
                        "title": f"Карточка {'дня' if c.kind == 'day' else 'недели'} · {calc.period_label(c.kind, c.start)}",
                        "where": "Карточка", "snippet": snip})
    for r in session.scalars(select(PeriodReport)):
        snip = _snippet(r.conclusions_text or "", needle)
        if snip:
            out.append({"type": "report", "url": f"/reports/{r.kind}/{r.start}", "date": r.start,
                        "title": f"Отчёт · {calc.period_label(r.kind, r.start)}", "where": "Выводы", "snippet": snip})
    return {"items": out[:200]}


# --- «Поделиться» без денег --------------------------------------------------------------------------------


@router.get("/share/trades")
def share_trades(ids: str | None = None, shots: bool = True, title: str | None = None, sc: Scope = Depends(scope),
                 f: trades_svc.Filters = Depends(trades_svc.filters_from_query), session: Session = SessionDep):
    """Один HTML-файл со сделками (по фильтрам или списку ids): только R, % риска и текст, скриншоты внутри."""
    ledger = ledger_for(session, sc)
    rows = trades_svc.apply_filters(ledger, f)
    opened = [ledger.trades[t.id] for t in trades_svc.apply_filters_others(ledger, f) if t.status == "open"]
    if ids:
        want = {int(x) for x in ids.split(",") if x.strip().isdigit()}
        rows = [r for r in rows if r.id in want]
        opened = [t for t in opened if t.id in want]
    name = title or ("Сделка" if ids and len(rows) + len(opened) == 1 else "Сделки")
    doc = share_svc.build(name, rows, ledger.trades, shots, opened)
    fname = f"trades-{date.today():%Y-%m-%d}.html"
    return Response(doc, media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})
