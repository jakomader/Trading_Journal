"""Брокер и рынок: подключение T-Invest, синхронизация счетов, свечи сделки, живые цены, MAE/MFE, дисциплина."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import discipline
from ..models import Account, Tag, Trade
from ..services import market, tinvest
from ..services import settings as settings_svc
from ..services import trades as trades_svc
from .deps import Scope, SessionDep, ledger_for, scope

router = APIRouter(prefix="/api", tags=["Брокер и рынок"])


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=512)


class SyncIn(BaseModel):
    account_id: int | None = None
    auto: bool = False  # автосинхронизация при открытии журнала — только счета, не обновлявшиеся 5 минут


def _err(e: Exception) -> HTTPException:
    return HTTPException(502, str(e))


# --- T-Invest ---------------------------------------------------------------------------------------------


@router.get("/tinvest/status")
def tinvest_status(session: Session = SessionDep):
    token = tinvest.get_token(session)
    accounts = session.scalars(select(Account).where(Account.tinvest_account_id.is_not(None))).all()
    return {"has_token": bool(token), "token_hint": f"…{token[-4:]}" if token else None,
            "linked": [{"id": a.id, "name": a.name, "tinvest_account_id": a.tinvest_account_id, "api_enabled": a.api_enabled,
                        "last_sync_at": a.last_sync_at, "last_sync_info": a.last_sync_info} for a in accounts]}


@router.put("/tinvest/token")
def set_token(data: TokenIn, session: Session = SessionDep):
    token = data.token.strip()
    try:
        with tinvest.Client(token) as api:
            accounts = api.accounts()
    except tinvest.TInvestError as e:
        raise HTTPException(400, str(e)) from None
    settings_svc.set_secret(session, tinvest.TOKEN_KEY, token)
    return {"ok": True, "accounts": accounts}


@router.delete("/tinvest/token", status_code=204)
def delete_token(session: Session = SessionDep):
    settings_svc.set_secret(session, tinvest.TOKEN_KEY, None)


@router.get("/tinvest/accounts")
def tinvest_accounts(session: Session = SessionDep):
    try:
        with tinvest.client(session) as api:
            return api.accounts()
    except tinvest.TInvestError as e:
        raise _err(e) from None


@router.post("/tinvest/sync")
def sync(data: SyncIn, session: Session = SessionDep):
    if data.account_id:
        accounts = [trades_svc.get_account(session, data.account_id)]
    elif data.auto:
        if not tinvest.get_token(session):
            return {"results": [], "changed": False}
        accounts = tinvest.due_accounts(session)
    else:
        accounts = session.scalars(select(Account).where(Account.api_enabled.is_(True), Account.archived.is_(False))).all()
    results, changed = [], False
    for a in accounts:
        try:
            info = tinvest.sync_account(session, a)
            changed |= bool(info["trades_new"] or info["trades_updated"] or info["cash_new"])
            results.append({"account_id": a.id, "name": a.name, **info})
        except tinvest.TInvestError as e:
            if data.account_id:
                raise _err(e) from None
            results.append({"account_id": a.id, "name": a.name, "ok": False, "error": str(e)})
    return {"results": results, "changed": changed}


# --- Свечи и MAE/MFE --------------------------------------------------------------------------------------


def _trade(session: Session, trade_id: int) -> Trade:
    t = session.get(Trade, trade_id)
    if t is None:
        raise HTTPException(404, "Сделка не найдена")
    return t


@router.get("/market/trades/{trade_id}/candles")
def trade_candles(trade_id: int, interval: str | None = None, session: Session = SessionDep):
    """Свечи вокруг сделки для графика; заодно считает MAE/MFE закрытой сделки, если их ещё нет."""
    t = _trade(session, trade_id)
    if t.instrument is None:
        raise HTTPException(422, "У сделки нет инструмента")
    src = market.source_for(session, t.instrument)
    if src is None:
        msg = (f"Котировки {t.instrument.symbol} (СПБ биржа) есть только в T-Invest — подключите токен в «Настройках» → «T-Invest API»"
               if market.tinvest_only(t.instrument) and not tinvest.get_token(session)
               else f"Нет источника котировок для {t.instrument.symbol}: графики строятся по инструментам Мосбиржи и T-Invest (нужен токен)")
        return {"source": None, "candles": [], "message": msg}
    iv, start, end = market.chart_window(src, t.entry_at, t.exit_at)
    if interval in market.intervals_for(src):
        iv = interval
        sec = market.INTERVALS[iv][0]
        span = end - start
        if span.total_seconds() / sec > 2000:  # мелкий интервал на длинной сделке — окно вокруг входа
            start = market.aware(t.entry_at) - timedelta(seconds=sec * 300)
            end = min(market.aware(t.entry_at) + timedelta(seconds=sec * 1200), end)
    try:
        cs = market.candles(session, src, start, end, iv)
        if t.mae is None and t.status == "closed":
            if market.compute_excursion(session, t, src):
                session.commit()
    except market.MarketError as e:
        raise _err(e) from None
    return {"source": src.label, "interval": iv, "intervals": market.intervals_for(src),
            "candles": [c.out() for c in cs], "mae": t.mae, "mfe": t.mfe,
            "point_value": t.instrument.point_value}


class ExcursionIn(BaseModel):
    account_id: int | None = None
    limit: int = Field(default=40, ge=1, le=200)


@router.post("/market/excursions")
def compute_excursions(data: ExcursionIn, session: Session = SessionDep):
    """MAE/MFE для закрытых сделок, где их ещё нет (пачкой, чтобы не упереться в лимиты API)."""
    q = select(Trade).where(Trade.status == "closed", Trade.excursion_at.is_(None), Trade.exit_at.is_not(None),
                            Trade.entry_price.is_not(None)).order_by(Trade.entry_at.desc())
    if data.account_id:
        q = q.where(Trade.account_id == data.account_id)
    todo = session.scalars(q).unique().all()
    done = failed = 0
    sources: dict[int, market.Source | None] = {}
    errors: list[str] = []
    for t in todo[: data.limit]:
        if t.instrument_id not in sources:
            sources[t.instrument_id] = market.source_for(session, t.instrument)
        src = sources[t.instrument_id]
        try:
            ok = src is not None and market.compute_excursion(session, t, src)
        except market.MarketError as e:
            errors.append(str(e))
            ok = False
        if ok:
            done += 1
        else:
            failed += 1
            t.excursion_at = datetime.now()  # не пытаться бесконечно: нет котировок для инструмента
    session.commit()
    return {"done": done, "failed": failed, "left": max(len(todo) - data.limit, 0), "errors": errors[:3]}


# --- Живые цены открытых позиций -------------------------------------------------------------------------


@router.get("/market/live")
def live(session: Session = SessionDep):
    """Цены открытых сделок и нереализованный результат. Цена одного инструмента запрашивается не чаще раза в 40 с."""
    trades = session.scalars(select(Trade).where(Trade.status == "open")).unique().all()
    srcs = {t.id: market.source_for(session, t.instrument) for t in trades if t.instrument and t.entry_price is not None}
    prices = market.last_prices(session, [s for s in srcs.values() if s])
    items = []
    for t in trades:
        s = srcs.get(t.id)
        p = prices.get((s.kind, s.id)) if s else None
        item = {"trade_id": t.id, "account_id": t.account_id, "source": s.label if s else None, "price": None}
        if p:
            u = market.unrealized(t, p["price"])
            dist = abs((t.entry_price or 0) - t.stop_loss) if t.stop_loss is not None else 0
            sign = 1 if t.direction == "long" else -1
            item.update(price=p["price"], time=p["time"], unrealized=u, unrealized_base=u * (t.fx_rate or 1.0),
                        r=sign * (p["price"] - t.entry_price) / dist if dist else None)
        items.append(item)
    err = prices.get(("error", ""))
    return {"items": items, "ttl": market.LIVE_TTL, "error": err["error"] if err else None}


# --- Дисциплина --------------------------------------------------------------------------------------------


@router.get("/stats/discipline")
def stats_discipline(sc: Scope = Depends(scope), f: trades_svc.Filters = Depends(trades_svc.filters_from_query),
                     session: Session = SessionDep):
    ledger = ledger_for(session, sc)
    rows = trades_svc.apply_filters(ledger, f)
    kinds = {t.name: t.kind for t in session.scalars(select(Tag))}
    return {"currency": ledger.currency, "checklist": discipline.checklist_stats(rows, ledger.trades),
            "mistakes": discipline.mistakes(rows, kinds), "excursions": discipline.excursions(rows, ledger.trades)}
