"""Сделки: список, карточка, создание с проверкой лимитов, соседние сделки."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import calc
from ..models import Trade
from ..schemas import TradeIn
from ..services import media as media_svc, trades as trades_svc
from .deps import Scope, SessionDep, ledger_for, scope

router = APIRouter(prefix="/api/trades", tags=["Сделки"])

SORT_KEYS = {
    "date": lambda r: (r.trade.entry_at, r.id),
    "pnl": lambda r: r.net_base,
    "r": lambda r: r.r,
    "ret": lambda r: r.ret,
    "instrument": lambda r: r.trade.instrument or "",
    "setup": lambda r: r.trade.setup or "",
    "grade": lambda r: {"A+": 0, "A": 1, "B+": 2, "B": 3}.get(r.trade.grade or "", 9),
    "risk": lambda r: r.trade.risk_pct,
}


@router.get("")
def list_trades(
    sort: str = "date",
    order: str = "desc",
    limit: int = 1000,
    offset: int = 0,
    sc: Scope = Depends(scope),
    f: trades_svc.Filters = Depends(trades_svc.filters_from_query),
    session: Session = SessionDep,
):
    ledger = ledger_for(session, sc)
    rows = trades_svc.apply_filters(ledger, f)
    key = SORT_KEYS.get(sort, SORT_KEYS["date"])
    rows = sorted(rows, key=key, reverse=order == "desc")
    page = rows[offset: offset + limit]
    return {
        "total": len(rows),
        "currency": ledger.currency,
        "items": [trades_svc.trade_out(ledger.trades[r.id], r, ledger.settings, full=False) for r in page],
    }


def _check(session: Session, account_id: int, entry_at: datetime, trade_id: int | None) -> dict:
    ledger = trades_svc.account_ledger(session, trades_svc.get_account(session, account_id))
    return calc.check_new_trade(ledger.rows, ledger.settings, entry_at, date.today(), trade_id)


@router.get("/check")
def check_trade(account_id: int, entry_at: datetime, trade_id: int | None = None, session: Session = SessionDep):
    """Предпроверка для формы: заблокирована ли сделка лимитом и будет ли нарушением."""
    return _check(session, account_id, entry_at.replace(tzinfo=None), trade_id)


@router.get("/{trade_id}")
def get_trade(trade_id: int, session: Session = SessionDep):
    t = session.get(Trade, trade_id)
    if t is None:
        raise HTTPException(404, "Сделка не найдена")
    ledger = trades_svc.account_ledger(session, t.account)
    return trades_svc.trade_out(t, ledger.by_id.get(t.id), ledger.settings)


@router.get("/{trade_id}/neighbors")
def neighbors(trade_id: int, sc: Scope = Depends(scope),
              f: trades_svc.Filters = Depends(trades_svc.filters_from_query), session: Session = SessionDep):
    """Предыдущая и следующая сделки (хронологически, с учётом фильтров) — для лайтбокса."""
    ledger = ledger_for(session, sc)
    rows = trades_svc.apply_filters(ledger, f)
    ids = [r.id for r in rows]
    if trade_id not in ids:
        return {"prev": None, "next": None}
    i = ids.index(trade_id)
    return {"prev": ids[i - 1] if i > 0 else None, "next": ids[i + 1] if i + 1 < len(ids) else None}


def _save(session: Session, t: Trade, data: TradeIn, trade_id: int | None) -> dict:
    entry = data.entry_at.replace(tzinfo=None)
    moved = trade_id is None or t.entry_at != entry or t.account_id != data.account_id
    chk = _check(session, data.account_id, entry, trade_id) if moved else None
    if chk and chk["blocked"]:
        raise HTTPException(
            423,
            detail={"message": chk["message"], "blocked_until": str(chk["blocked_until"]), "periods": chk["exceeded"]},
        )
    warnings = trades_svc.apply_payload(session, t, data)
    if trade_id is None:
        session.add(t)
    session.commit()
    ledger = trades_svc.account_ledger(session, t.account)
    out = trades_svc.trade_out(t, ledger.by_id.get(t.id), ledger.settings)
    if chk and chk["violation"]:
        warnings.append(chk["message"])
    if out["risk_mismatch"]:
        warnings.append(
            f"Риск {t.risk_pct * 100:g}% не соответствует оценке {t.grade} ({out['expected_risk'] * 100:g}%)"
        )
    out["warnings"] = warnings
    return out


@router.post("", status_code=201)
def create_trade(data: TradeIn, session: Session = SessionDep):
    t = Trade(source="manual")
    return _save(session, t, data, None)


@router.put("/{trade_id}")
def update_trade(trade_id: int, data: TradeIn, session: Session = SessionDep):
    t = session.get(Trade, trade_id)
    if t is None:
        raise HTTPException(404, "Сделка не найдена")
    return _save(session, t, data, trade_id)


@router.delete("/{trade_id}", status_code=204)
def delete_trade(trade_id: int, session: Session = SessionDep):
    t = session.get(Trade, trade_id)
    if t is None:
        raise HTTPException(404, "Сделка не найдена")
    for m in list(t.media):
        media_svc.delete_files(m)
    session.delete(t)
    session.commit()
