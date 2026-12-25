"""Сделки: список, карточка, создание с проверкой лимитов, соседние сделки."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import calc, config
from ..models import Media, Note, Trade, TradeUpdate
from ..schemas import CopyIn, TradeIn, TradeUpdateIn
from ..services import backup as backup_svc
from ..services import media as media_svc
from ..services import trades as trades_svc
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
    account_scope: Scope = Depends(scope),
    filters: trades_svc.Filters = Depends(trades_svc.filters_from_query),
    session: Session = SessionDep,
):
    ledger = ledger_for(session, account_scope)
    rows = trades_svc.apply_filters(ledger, filters)
    items = [(r.trade, r) for r in rows] + [
        (t, None) for t in trades_svc.apply_filters_others(ledger, filters)
    ]
    key = SORT_KEYS.get(sort, SORT_KEYS["date"])
    items.sort(key=lambda x: key(*x), reverse=order == "desc")
    page = items[offset : offset + limit]
    out = []
    for trade, row in page:
        item = trades_svc.trade_out(ledger.trades[trade.id], row, ledger.settings, full=False)
        if row is None and trade.status == "missed":
            item["potential_r"] = calc.potential_r(trade, ledger.rows, ledger.settings)
        out.append(item)
    return {"total": len(items), "currency": ledger.currency, "items": out}


def _check(session: Session, account_id: int, entry_at: datetime, trade_id: int | None) -> dict:
    ledger = trades_svc.account_ledger(session, trades_svc.get_account(session, account_id))
    return calc.check_new_trade(ledger.rows, ledger.settings, entry_at, date.today(), trade_id)


@router.get("/check")
def check_trade(
    account_id: int, entry_at: datetime, trade_id: int | None = None, session: Session = SessionDep
):
    """Предпроверка для формы: заблокирована ли сделка лимитом и будет ли нарушением."""
    return _check(session, account_id, entry_at.replace(tzinfo=None), trade_id)


@router.get("/{trade_id}")
def get_trade(trade_id: int, session: Session = SessionDep):
    trade = session.get(Trade, trade_id)
    if trade is None:
        raise HTTPException(404, "Сделка не найдена")
    ledger = trades_svc.account_ledger(session, trade.account)
    return trades_svc.trade_out(trade, ledger.by_id.get(trade.id), ledger.settings)


@router.get("/{trade_id}/neighbors")
def neighbors(
    trade_id: int,
    account_scope: Scope = Depends(scope),
    filters: trades_svc.Filters = Depends(trades_svc.filters_from_query),
    session: Session = SessionDep,
):
    """Предыдущая и следующая сделки (хронологически, с учётом фильтров) - для лайтбокса."""
    ledger = ledger_for(session, account_scope)
    rows = trades_svc.apply_filters(ledger, filters)
    ids = [r.id for r in rows]
    if trade_id not in ids:
        return {"prev": None, "next": None}
    i = ids.index(trade_id)
    return {"prev": ids[i - 1] if i > 0 else None, "next": ids[i + 1] if i + 1 < len(ids) else None}


def _save(session: Session, trade: Trade, data: TradeIn, trade_id: int | None) -> dict:
    entry = data.entry_at.replace(tzinfo=None)
    moved = trade_id is None or trade.entry_at != entry or trade.account_id != data.account_id
    # пропущенный сетап - не вход в рынок, лимит его не блокирует
    chk = (
        _check(session, data.account_id, entry, trade_id)
        if moved and data.status != "missed"
        else None
    )
    if chk and chk["blocked"]:
        raise HTTPException(
            423,
            detail={
                "message": chk["message"],
                "blocked_until": str(chk["blocked_until"]),
                "periods": chk["exceeded"],
            },
        )
    warnings = trades_svc.apply_payload(session, trade, data)
    if trade_id is None:
        session.add(trade)
    session.commit()
    ledger = trades_svc.account_ledger(session, trade.account)
    out = trades_svc.trade_out(trade, ledger.by_id.get(trade.id), ledger.settings)
    if chk and chk["violation"]:
        warnings.append(chk["message"])
    if out["risk_mismatch"]:
        warnings.append(
            f"Риск {trade.risk_pct * 100:g}% не соответствует оценке {trade.grade} ({out['expected_risk'] * 100:g}%)"
        )
    out["warnings"] = warnings
    return out


@router.post("", status_code=201)
def create_trade(data: TradeIn, session: Session = SessionDep):
    trade = Trade(source="manual")
    return _save(session, trade, data, None)


@router.put("/{trade_id}")
def update_trade(trade_id: int, data: TradeIn, session: Session = SessionDep):
    trade = session.get(Trade, trade_id)
    if trade is None:
        raise HTTPException(404, "Сделка не найдена")
    return _save(session, trade, data, trade_id)


def _out(session: Session, trade: Trade) -> dict:
    ledger = trades_svc.account_ledger(session, trade.account)
    return trades_svc.trade_out(trade, ledger.by_id.get(trade.id), ledger.settings)


@router.post("/{trade_id}/breakeven")
def breakeven(trade_id: int, on: bool = True, session: Session = SessionDep):
    """Стоп перенесён на вход: позиция больше не рискует депозитом (дневной лимит её не считает).
    Исходный стоп остаётся - по нему считается R."""
    trade = session.get(Trade, trade_id)
    if trade is None:
        raise HTTPException(404, "Сделка не найдена")
    trade.breakeven_at = datetime.now().replace(microsecond=0) if on else None
    session.commit()
    return _out(session, trade)


@router.post("/{trade_id}/updates", status_code=201)
def add_update(trade_id: int, data: TradeUpdateIn, session: Session = SessionDep):
    trade = session.get(Trade, trade_id)
    if trade is None:
        raise HTTPException(404, "Сделка не найдена")
    trade.updates.append(
        TradeUpdate(
            at=(data.at or datetime.now()).replace(tzinfo=None, microsecond=0),
            text=data.text.strip(),
        )
    )
    session.commit()
    return _out(session, trade)


@router.delete("/updates/{update_id}", status_code=204)
def delete_update(update_id: int, session: Session = SessionDep):
    update = session.get(TradeUpdate, update_id)
    if update is None:
        raise HTTPException(404, "Запись не найдена")
    session.delete(update)
    session.commit()


@router.post("/{trade_id}/copy", status_code=201)
def copy_trade(trade_id: int, data: CopyIn, session: Session = SessionDep):
    """Копия сделки на другие счета (Copy Trade в Notion). По умолчанию с тем же R."""
    src = session.get(Trade, trade_id)
    if src is None:
        raise HTTPException(404, "Сделка не найдена")
    src_ledger = trades_svc.account_ledger(session, src.account)
    src_row = src_ledger.by_id.get(src.id)
    accounts = [
        trades_svc.get_account(session, i)
        for i in dict.fromkeys(data.account_ids)
        if i != src.account_id
    ]
    if (
        src.status != "missed"
    ):  # лимиты - как при обычном сохранении; если счёт заблокирован, не копируем никуда
        blocked = [
            (a, chk)
            for a in accounts
            if (chk := _check(session, a.id, src.entry_at, None))["blocked"]
        ]
        if blocked:
            raise HTTPException(
                423,
                detail={
                    "message": " ".join(f"{a.name}: {chk['message']}" for a, chk in blocked),
                    "blocked_until": str(max(chk["blocked_until"] for _, chk in blocked)),
                    "periods": sorted({p for _, chk in blocked for p in chk["exceeded"]}),
                },
            )
    created = []
    for acc in accounts:
        payload = TradeIn(
            account_id=acc.id,
            entry_at=src.entry_at,
            exit_at=src.exit_at,
            instrument_id=src.instrument_id,
            direction=src.direction,
            setup=src.setup.name if src.setup else None,
            grade=src.grade,
            currency=src.currency,
            fx_rate_manual=src.fx_rate_manual,
            risk_pct=src.risk_pct,
            entry_price=src.entry_price,
            exit_price=src.exit_price,
            stop_loss=src.stop_loss,
            take_profit=src.take_profit,
            volume=src.volume,
            leverage=src.leverage,
            pnl=src.pnl,
            commission=src.commission,
            plan_followed=src.plan_followed,
            comment=src.comment,
            tags=[x.name for x in src.tags],
            status=src.status,
            result_r=(
                src.result_r if src.result_r is not None else (src_row.r if src_row else None)
            )
            if data.same_r
            else None,
            timeframe=src.timeframe.name if src.timeframe else None,
            style=src.style.name if src.style else None,
            executions=[e.name for e in src.executions],
        )
        trade = Trade(source="copy", parent_id=src.id)
        trades_svc.apply_payload(session, trade, payload)
        session.add(trade)
        session.flush()
        created.append(trade.id)
    session.commit()
    return {"created": created}


def _review_images(session: Session, trade: Trade) -> list[Media]:
    """Картинки, вставленные в разбор сделки: хранятся без владельца - удалить, если больше нигде не используются."""
    out = []
    for rel in set(re.findall(r"/media/([^\"'\s)?#]+)", trade.review_html or "")):
        media = session.scalar(
            select(Media).where(
                Media.file_path == rel, Media.trade_id.is_(None), Media.note_id.is_(None)
            )
        )
        if media is None:
            continue
        like = f"%/media/{rel}%"
        used = session.scalar(
            select(func.count(Trade.id)).where(Trade.id != trade.id, Trade.review_html.like(like))
        ) or session.scalar(select(func.count(Note.id)).where(Note.content_html.like(like)))
        if not used:
            out.append(media)
    return out


@router.delete("/{trade_id}")
def delete_trade(trade_id: int, session: Session = SessionDep):
    """Удаление без следов: скриншоты и картинки разбора - с диска, старые версии записей вычищаются
    из журнала SQLite (удалённое и так затирается - secure_delete)."""
    trade = session.get(Trade, trade_id)
    if trade is None:
        raise HTTPException(404, "Сделка не найдена")
    created = trade.created_at
    for media in list(trade.media):
        media_svc.delete_files(media)
    for media in _review_images(session, trade):
        media_svc.delete_files(media)
        session.delete(media)
    session.delete(trade)
    session.commit()
    with session.get_bind().connect() as c:
        c.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    # резервные копии, сделанные после появления сделки, её содержат
    since = created.replace(tzinfo=UTC).timestamp() if created else 0
    backups = sum(
        1
        for b in backup_svc.list_backups()
        if (config.BACKUP_DIR / b["name"]).stat().st_mtime >= since
    )
    return {"deleted": trade_id, "backups": backups}
