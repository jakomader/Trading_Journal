"""Бэктесты: проверка сетапа на истории - сделки вносятся вручную, статистика считается сразу."""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config
from ..models import Backtest, BacktestTrade, Setup
from ..schemas import BacktestIn, BacktestTradeIn
from ..services import backtest as bt_svc
from ..services import media as media_svc
from .deps import SessionDep, not_found

router = APIRouter(prefix="/api/backtests", tags=["Бэктесты"])


def _get(session: Session, oid: int) -> Backtest:
    backtest = session.get(Backtest, oid)
    if backtest is None:
        raise not_found("Бэктест")
    return backtest


def _trades(session: Session, bt_id: int) -> list[BacktestTrade]:
    return list(
        session.scalars(
            select(BacktestTrade)
            .where(BacktestTrade.backtest_id == bt_id)
            .order_by(BacktestTrade.at, BacktestTrade.id)
        )
    )


def _bt_out(session: Session, backtest: Backtest) -> dict:
    setup = session.get(Setup, backtest.setup_id) if backtest.setup_id else None
    return {
        "id": backtest.id,
        "name": backtest.name,
        "setup_id": backtest.setup_id,
        "setup": setup.name if setup else None,
        "instrument": backtest.instrument,
        "timeframe": backtest.timeframe,
        "period_from": backtest.period_from,
        "period_to": backtest.period_to,
        "fee_r": backtest.fee_r,
        "rules": backtest.rules,
        "conclusions": backtest.conclusions,
        "position": backtest.position,
        "created_at": backtest.created_at,
    }


def _trade_out(backtest: Backtest, trade: BacktestTrade) -> dict:
    return {
        "id": trade.id,
        "at": trade.at,
        "direction": trade.direction,
        "entry": trade.entry,
        "stop": trade.stop,
        "take": trade.take,
        "exit": trade.exit,
        "r": trade.r,
        "net_r": bt_svc.net_r(backtest, trade),
        "outcome": bt_svc.outcome(bt_svc.net_r(backtest, trade)),
        "planned_rr": bt_svc.planned_rr(trade),
        "tags": trade.tags or [],
        "comment": trade.comment,
        "image_url": f"/media/{trade.image_path}" if trade.image_path else None,
        "thumb_url": f"/media/{trade.thumb_path}" if trade.thumb_path else None,
    }


def _drop_image(trade: BacktestTrade) -> None:
    for rel in (trade.image_path, trade.thumb_path):
        if rel:
            path = (config.MEDIA_DIR / rel).resolve()
            if config.MEDIA_DIR.resolve() in path.parents and path.exists():
                path.unlink()
    trade.image_path = trade.thumb_path = None


def _checkpoint(session: Session) -> None:
    """Удалённое не остаётся в журнале записи SQLite."""
    with session.get_bind().connect() as c:
        c.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")


@router.get("")
def backtests(session: Session = SessionDep):
    out = []
    for backtest in session.scalars(select(Backtest).order_by(Backtest.position, Backtest.id)):
        out.append(
            {
                **_bt_out(session, backtest),
                "stats": bt_svc.brief(backtest, _trades(session, backtest.id)),
            }
        )
    return out


def _apply(session: Session, backtest: Backtest, data: BacktestIn) -> None:
    if data.setup_id is not None and session.get(Setup, data.setup_id) is None:
        raise not_found("Сетап")
    if data.period_from and data.period_to and data.period_from > data.period_to:
        raise HTTPException(422, "Начало периода позже конца")
    for k, v in data.model_dump().items():
        if isinstance(v, str):
            v = v.strip() or (None if k != "name" else v)
        setattr(backtest, k, v)


@router.post("", status_code=201)
def create(data: BacktestIn, session: Session = SessionDep):
    backtest = Backtest()
    _apply(session, backtest, data)
    backtest.position = (
        data.position or (session.scalar(select(func.max(Backtest.position))) or 0) + 1
    )
    session.add(backtest)
    session.commit()
    return _bt_out(session, backtest)


@router.get("/{bt_id}")
def get(bt_id: int, session: Session = SessionDep):
    backtest = _get(session, bt_id)
    trades = _trades(session, backtest.id)
    return {
        **_bt_out(session, backtest),
        "trades": [_trade_out(backtest, t) for t in trades],
        "stats": bt_svc.stats(backtest, trades),
        "tags": sorted({x for t in trades for x in (t.tags or [])}),
    }


@router.put("/{bt_id}")
def update(bt_id: int, data: BacktestIn, session: Session = SessionDep):
    backtest = _get(session, bt_id)
    _apply(session, backtest, data)
    session.commit()
    return _bt_out(session, backtest)


@router.delete("/{bt_id}", status_code=204)
def delete(bt_id: int, session: Session = SessionDep):
    backtest = _get(session, bt_id)
    for trade in _trades(session, backtest.id):
        _drop_image(trade)
        session.delete(trade)
    session.flush()  # сначала сделки, потом сам бэктест
    session.delete(backtest)
    session.commit()
    _checkpoint(session)
    return Response(status_code=204)


def _trade_apply(trade: BacktestTrade, data: BacktestTradeIn) -> None:
    prices = (data.entry, data.stop, data.exit)
    if all(x is not None for x in prices):
        try:
            r_value = bt_svc.r_from_prices(data.direction, data.entry, data.stop, data.exit)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    elif data.r is not None:
        r_value = data.r
    else:
        raise HTTPException(422, "Укажите результат в R или цены входа, стопа и выхода")
    trade.at, trade.direction, trade.entry, trade.stop, trade.take, trade.exit = (
        data.at,
        data.direction,
        data.entry,
        data.stop,
        data.take,
        data.exit,
    )
    trade.r = round(r_value, 4)
    trade.tags = sorted({x.strip() for x in data.tags if x.strip()}) or None
    trade.comment = (data.comment or "").strip() or None


@router.post("/{bt_id}/trades", status_code=201)
def add_trade(bt_id: int, data: BacktestTradeIn, session: Session = SessionDep):
    backtest = _get(session, bt_id)
    trade = BacktestTrade(backtest_id=backtest.id)
    _trade_apply(trade, data)
    session.add(trade)
    session.commit()
    return _trade_out(backtest, trade)


def _get_trade(session: Session, bt_id: int, tid: int) -> tuple[Backtest, BacktestTrade]:
    trade = session.get(BacktestTrade, tid)
    if trade is None or trade.backtest_id != bt_id:
        raise not_found("Сделка бэктеста")
    return _get(session, bt_id), trade


@router.put("/{bt_id}/trades/{tid}")
def update_trade(bt_id: int, tid: int, data: BacktestTradeIn, session: Session = SessionDep):
    backtest, trade = _get_trade(session, bt_id, tid)
    _trade_apply(trade, data)
    session.commit()
    return _trade_out(backtest, trade)


@router.delete("/{bt_id}/trades/{tid}", status_code=204)
def delete_trade(bt_id: int, tid: int, session: Session = SessionDep):
    _bt, trade = _get_trade(session, bt_id, tid)
    _drop_image(trade)
    session.delete(trade)
    session.commit()
    _checkpoint(session)
    return Response(status_code=204)


@router.post("/{bt_id}/trades/{tid}/image")
async def trade_image(
    bt_id: int, tid: int, file: UploadFile = File(...), session: Session = SessionDep
):
    backtest, trade = _get_trade(session, bt_id, tid)
    try:
        rel, thumb, _w, _h = media_svc._save_image(await file.read())
    except media_svc.MediaError as e:
        raise HTTPException(422, str(e)) from None
    _drop_image(trade)  # прежний скриншот удаляется с диска
    trade.image_path, trade.thumb_path = rel, thumb
    session.commit()
    return _trade_out(backtest, trade)


@router.delete("/{bt_id}/trades/{tid}/image")
def delete_trade_image(bt_id: int, tid: int, session: Session = SessionDep):
    backtest, trade = _get_trade(session, bt_id, tid)
    _drop_image(trade)
    session.commit()
    return _trade_out(backtest, trade)
