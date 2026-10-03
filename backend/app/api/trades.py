"""Сделки: список, карточка, создание с проверкой лимитов, соседние сделки."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import calc
from ..models import Trade
from ..schemas import CopyIn, TradeIn
from ..services import media as media_svc, trades as trades_svc
from .deps import Scope, SessionDep, ledger_for, scope

router = APIRouter(prefix="/api/trades", tags=["Сделки"])

# Ключи сортировки: (сделка, строка леджера или None для открытых/пропущенных)
SORT_KEYS = {
    "date": lambda t, r: (t.entry_at, t.id),
    "pnl": lambda t, r: r.net_base if r else 0.0,
    "r": lambda t, r: r.r if r else 0.0,
    "ret": lambda t, r: r.ret if r else 0.0,
    "instrument": lambda t, r: t.instrument or "",
    "setup": lambda t, r: t.setup or "",
    "grade": lambda t, r: {"A+": 0, "A": 1, "B+": 2, "B": 3}.get(t.grade or "", 9),
    "risk": lambda t, r: t.risk_pct,
    "duration": lambda t, r: t.duration_min or 0.0,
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
    items = [(r.trade, r) for r in rows] + [(t, None) for t in trades_svc.apply_filters_others(ledger, f)]
    key = SORT_KEYS.get(sort, SORT_KEYS["date"])
    items.sort(key=lambda x: key(*x), reverse=order == "desc")
    page = items[offset: offset + limit]
    out = []
    for t, r in page:
        item = trades_svc.trade_out(ledger.trades[t.id], r, ledger.settings, full=False)
        if r is None and t.status == "missed":
            item["potential_r"] = calc.potential_r(t, ledger.rows, ledger.settings)
        out.append(item)
    return {"total": len(items), "currency": ledger.currency, "items": out}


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
    # пропущенный сетап — не вход в рынок, лимит его не блокирует
    chk = _check(session, data.account_id, entry, trade_id) if moved and data.status != "missed" else None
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


@router.post("/{trade_id}/copy", status_code=201)
def copy_trade(trade_id: int, data: CopyIn, session: Session = SessionDep):
    """Копия сделки на другие счета (Copy Trade в Notion). По умолчанию с тем же R."""
    src = session.get(Trade, trade_id)
    if src is None:
        raise HTTPException(404, "Сделка не найдена")
    src_ledger = trades_svc.account_ledger(session, src.account)
    src_row = src_ledger.by_id.get(src.id)
    created = []
    for acc_id in data.account_ids:
        if acc_id == src.account_id:
            continue
        acc = trades_svc.get_account(session, acc_id)
        payload = TradeIn(
            account_id=acc.id, entry_at=src.entry_at, exit_at=src.exit_at, instrument_id=src.instrument_id,
            direction=src.direction, setup=src.setup.name if src.setup else None, grade=src.grade,
            currency=src.currency, fx_rate_manual=src.fx_rate_manual,
            risk_pct=src.risk_pct,
            entry_price=src.entry_price, exit_price=src.exit_price, stop_loss=src.stop_loss, volume=src.volume, leverage=src.leverage,
            pnl=src.pnl, commission=src.commission, plan_followed=src.plan_followed, comment=src.comment,
            tags=[x.name for x in src.tags], status=src.status,
            result_r=(src.result_r if src.result_r is not None else (src_row.r if src_row else None))
            if data.same_r else None,
            timeframe=src.timeframe.name if src.timeframe else None, style=src.style.name if src.style else None,
            executions=[e.name for e in src.executions],
        )
        t = Trade(source="copy", parent_id=src.id)
        trades_svc.apply_payload(session, t, payload)
        session.add(t)
        session.flush()
        created.append(t.id)
    session.commit()
    return {"created": created}


@router.delete("/{trade_id}", status_code=204)
def delete_trade(trade_id: int, session: Session = SessionDep):
    t = session.get(Trade, trade_id)
    if t is None:
        raise HTTPException(404, "Сделка не найдена")
    for m in list(t.media):
        media_svc.delete_files(m)
    session.delete(t)
    session.commit()
