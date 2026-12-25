"""Рынок: свечи сделки, живые цены открытых позиций, MAE/MFE (ISS Мосбиржи), статистика дисциплины."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import discipline
from ..models import Tag, Trade
from ..services import market
from ..services import trades as trades_svc
from .deps import Scope, SessionDep, ledger_for, scope

router = APIRouter(prefix="/api", tags=["Рынок"])


def _err(e: Exception) -> HTTPException:
    return HTTPException(502, str(e))


# Свечи и MAE/MFE


def _trade(session: Session, trade_id: int) -> Trade:
    trade = session.get(Trade, trade_id)
    if trade is None:
        raise HTTPException(404, "Сделка не найдена")
    return trade


@router.get("/market/trades/{trade_id}/candles")
def trade_candles(trade_id: int, interval: str | None = None, session: Session = SessionDep):
    """Свечи вокруг сделки для графика; заодно считает MAE/MFE закрытой сделки, если их ещё нет."""
    trade = _trade(session, trade_id)
    if trade.instrument is None:
        raise HTTPException(422, "У сделки нет инструмента")
    src = market.source_for(session, trade.instrument)
    if src is None:
        return {
            "source": None,
            "candles": [],
            "message": f"Нет котировок для {trade.instrument.symbol}: графики строятся по инструментам Мосбиржи",
        }
    candle_interval, start, end = market.chart_window(src, trade.entry_at, trade.exit_at)
    if interval in market.intervals_for(src):
        candle_interval = interval
        sec = market.INTERVALS[candle_interval][0]
        span = end - start
        if (
            span.total_seconds() / sec > 2000
        ):  # мелкий интервал на длинной сделке - окно вокруг входа
            start = market.aware(trade.entry_at) - timedelta(seconds=sec * 300)
            end = min(market.aware(trade.entry_at) + timedelta(seconds=sec * 1200), end)
    try:
        candle_list = market.candles(session, src, start, end, candle_interval)
        if trade.mae is None and trade.status == "closed":
            if market.compute_excursion(session, trade, src):
                session.commit()
    except market.MarketError as e:
        raise _err(e) from None
    return {
        "source": src.label,
        "interval": candle_interval,
        "intervals": market.intervals_for(src),
        "candles": [c.out() for c in candle_list],
        "mae": trade.mae,
        "mfe": trade.mfe,
    }


class ExcursionIn(BaseModel):
    account_id: int | None = None
    limit: int = Field(default=40, ge=1, le=200)


@router.post("/market/excursions")
def compute_excursions(data: ExcursionIn, session: Session = SessionDep):
    """MAE/MFE для закрытых сделок, где их ещё нет (пачкой, чтобы не упереться в лимиты API)."""
    query = (
        select(Trade)
        .where(
            Trade.status == "closed",
            Trade.excursion_at.is_(None),
            Trade.exit_at.is_not(None),
            Trade.entry_price.is_not(None),
        )
        .order_by(Trade.entry_at.desc())
    )
    if data.account_id:
        query = query.where(Trade.account_id == data.account_id)
    todo = session.scalars(query).unique().all()
    done = failed = 0
    sources: dict[int, market.Source | None] = {}
    errors: list[str] = []
    for trade in todo[: data.limit]:
        if trade.instrument_id not in sources:
            sources[trade.instrument_id] = market.source_for(session, trade.instrument)
        src = sources[trade.instrument_id]
        try:
            ok = src is not None and market.compute_excursion(session, trade, src)
        except market.MarketError as e:
            errors.append(str(e))
            ok = False
        if ok:
            done += 1
        else:
            failed += 1
            trade.excursion_at = (
                datetime.now()
            )  # не пытаться бесконечно: нет котировок для инструмента
    session.commit()
    return {
        "done": done,
        "failed": failed,
        "left": max(len(todo) - data.limit, 0),
        "errors": errors[:3],
    }


# Живые цены открытых позиций


@router.get("/market/live")
def live(session: Session = SessionDep):
    """Цены открытых сделок и нереализованный результат. Цена одного инструмента запрашивается не чаще раза в 40 с."""
    trades = session.scalars(select(Trade).where(Trade.status == "open")).unique().all()
    srcs = {
        t.id: market.source_for(session, t.instrument)
        for t in trades
        if t.instrument and t.entry_price is not None
    }
    prices = market.last_prices(session, [s for s in srcs.values() if s])
    items = []
    for trade in trades:
        s = srcs.get(trade.id)
        price = prices.get((s.kind, s.id)) if s else None
        item = {
            "trade_id": trade.id,
            "account_id": trade.account_id,
            "source": s.label if s else None,
            "price": None,
        }
        if price:
            unrealized = market.unrealized(trade, price["price"])
            dist = (
                abs((trade.entry_price or 0) - trade.stop_loss)
                if trade.stop_loss is not None
                else 0
            )
            sign = 1 if trade.direction == "long" else -1
            item.update(
                price=price["price"],
                time=price["time"],
                unrealized=unrealized,
                unrealized_base=unrealized * (trade.fx_rate or 1.0),
                r=sign * (price["price"] - trade.entry_price) / dist if dist else None,
            )
        items.append(item)
    err = prices.get(("error", ""))
    return {"items": items, "ttl": market.LIVE_TTL, "error": err["error"] if err else None}


# Дисциплина


@router.get("/stats/discipline")
def stats_discipline(
    account_scope: Scope = Depends(scope),
    filters: trades_svc.Filters = Depends(trades_svc.filters_from_query),
    session: Session = SessionDep,
):
    ledger = ledger_for(session, account_scope)
    rows = trades_svc.apply_filters(ledger, filters)
    kinds = {t.name: t.kind for t in session.scalars(select(Tag))}
    return {
        "currency": ledger.currency,
        "checklist": discipline.checklist_stats(rows, ledger.trades),
        "mistakes": discipline.mistakes(rows, kinds),
        "excursions": discipline.excursions(rows, ledger.trades),
    }
