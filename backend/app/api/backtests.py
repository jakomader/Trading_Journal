"""Бэктесты: проверка сетапа на истории — сделки вносятся вручную, статистика считается сразу."""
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
    bt = session.get(Backtest, oid)
    if bt is None:
        raise not_found("Бэктест")
    return bt


def _trades(session: Session, bt_id: int) -> list[BacktestTrade]:
    return list(session.scalars(select(BacktestTrade).where(BacktestTrade.backtest_id == bt_id)
                                .order_by(BacktestTrade.at, BacktestTrade.id)))


def _bt_out(session: Session, bt: Backtest) -> dict:
    setup = session.get(Setup, bt.setup_id) if bt.setup_id else None
    return {"id": bt.id, "name": bt.name, "setup_id": bt.setup_id, "setup": setup.name if setup else None,
            "instrument": bt.instrument, "timeframe": bt.timeframe, "period_from": bt.period_from, "period_to": bt.period_to,
            "start_balance": bt.start_balance, "currency": bt.currency, "risk_pct": bt.risk_pct, "compounding": bt.compounding,
            "fee_r": bt.fee_r, "rules": bt.rules, "conclusions": bt.conclusions, "position": bt.position, "created_at": bt.created_at}


def _trade_out(bt: Backtest, t: BacktestTrade) -> dict:
    return {"id": t.id, "at": t.at, "direction": t.direction, "entry": t.entry, "stop": t.stop, "take": t.take, "exit": t.exit,
            "r": t.r, "net_r": bt_svc.net_r(bt, t), "outcome": bt_svc.outcome(bt_svc.net_r(bt, t)), "planned_rr": bt_svc.planned_rr(t),
            "tags": t.tags or [], "comment": t.comment,
            "image_url": f"/media/{t.image_path}" if t.image_path else None,
            "thumb_url": f"/media/{t.thumb_path}" if t.thumb_path else None}


def _drop_image(t: BacktestTrade) -> None:
    for rel in (t.image_path, t.thumb_path):
        if rel:
            p = (config.MEDIA_DIR / rel).resolve()
            if config.MEDIA_DIR.resolve() in p.parents and p.exists():
                p.unlink()
    t.image_path = t.thumb_path = None


def _checkpoint(session: Session) -> None:
    """Удалённое не остаётся в журнале записи SQLite."""
    with session.get_bind().connect() as c:
        c.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")


@router.get("")
def backtests(session: Session = SessionDep):
    out = []
    for bt in session.scalars(select(Backtest).order_by(Backtest.position, Backtest.id)):
        out.append({**_bt_out(session, bt), "stats": bt_svc.brief(bt, _trades(session, bt.id))})
    return out


def _apply(session: Session, bt: Backtest, data: BacktestIn) -> None:
    if data.setup_id is not None and session.get(Setup, data.setup_id) is None:
        raise not_found("Сетап")
    if data.period_from and data.period_to and data.period_from > data.period_to:
        raise HTTPException(422, "Начало периода позже конца")
    for k, v in data.model_dump().items():
        if isinstance(v, str):
            v = v.strip() or (None if k != "name" else v)
        setattr(bt, k, v)


@router.post("", status_code=201)
def create(data: BacktestIn, session: Session = SessionDep):
    bt = Backtest()
    _apply(session, bt, data)
    bt.position = data.position or (session.scalar(select(func.max(Backtest.position))) or 0) + 1
    session.add(bt)
    session.commit()
    return _bt_out(session, bt)


@router.get("/{bt_id}")
def get(bt_id: int, session: Session = SessionDep):
    bt = _get(session, bt_id)
    trades = _trades(session, bt.id)
    return {**_bt_out(session, bt), "trades": [_trade_out(bt, t) for t in trades], "stats": bt_svc.stats(bt, trades),
            "tags": sorted({x for t in trades for x in (t.tags or [])})}


@router.put("/{bt_id}")
def update(bt_id: int, data: BacktestIn, session: Session = SessionDep):
    bt = _get(session, bt_id)
    _apply(session, bt, data)
    session.commit()
    return _bt_out(session, bt)


@router.delete("/{bt_id}", status_code=204)
def delete(bt_id: int, session: Session = SessionDep):
    bt = _get(session, bt_id)
    for t in _trades(session, bt.id):
        _drop_image(t)
        session.delete(t)
    session.flush()  # сначала сделки, потом сам бэктест
    session.delete(bt)
    session.commit()
    _checkpoint(session)
    return Response(status_code=204)


def _trade_apply(t: BacktestTrade, data: BacktestTradeIn) -> None:
    prices = (data.entry, data.stop, data.exit)
    if all(x is not None for x in prices):
        try:
            r = bt_svc.r_from_prices(data.direction, data.entry, data.stop, data.exit)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    elif data.r is not None:
        r = data.r
    else:
        raise HTTPException(422, "Укажите результат в R или цены входа, стопа и выхода")
    t.at, t.direction, t.entry, t.stop, t.take, t.exit = data.at, data.direction, data.entry, data.stop, data.take, data.exit
    t.r = round(r, 4)
    t.tags = sorted({x.strip() for x in data.tags if x.strip()}) or None
    t.comment = (data.comment or "").strip() or None


@router.post("/{bt_id}/trades", status_code=201)
def add_trade(bt_id: int, data: BacktestTradeIn, session: Session = SessionDep):
    bt = _get(session, bt_id)
    t = BacktestTrade(backtest_id=bt.id)
    _trade_apply(t, data)
    session.add(t)
    session.commit()
    return _trade_out(bt, t)


def _get_trade(session: Session, bt_id: int, tid: int) -> tuple[Backtest, BacktestTrade]:
    t = session.get(BacktestTrade, tid)
    if t is None or t.backtest_id != bt_id:
        raise not_found("Сделка бэктеста")
    return _get(session, bt_id), t


@router.put("/{bt_id}/trades/{tid}")
def update_trade(bt_id: int, tid: int, data: BacktestTradeIn, session: Session = SessionDep):
    bt, t = _get_trade(session, bt_id, tid)
    _trade_apply(t, data)
    session.commit()
    return _trade_out(bt, t)


@router.delete("/{bt_id}/trades/{tid}", status_code=204)
def delete_trade(bt_id: int, tid: int, session: Session = SessionDep):
    _bt, t = _get_trade(session, bt_id, tid)
    _drop_image(t)
    session.delete(t)
    session.commit()
    _checkpoint(session)
    return Response(status_code=204)


@router.post("/{bt_id}/trades/{tid}/image")
async def trade_image(bt_id: int, tid: int, file: UploadFile = File(...), session: Session = SessionDep):
    bt, t = _get_trade(session, bt_id, tid)
    try:
        rel, thumb, _w, _h = media_svc._save_image(await file.read())
    except media_svc.MediaError as e:
        raise HTTPException(422, str(e)) from None
    _drop_image(t)  # прежний скриншот удаляется с диска
    t.image_path, t.thumb_path = rel, thumb
    session.commit()
    return _trade_out(bt, t)


@router.delete("/{bt_id}/trades/{tid}/image")
def delete_trade_image(bt_id: int, tid: int, session: Session = SessionDep):
    bt, t = _get_trade(session, bt_id, tid)
    _drop_image(t)
    session.commit()
    return _trade_out(bt, t)
