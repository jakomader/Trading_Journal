"""Справочники: инструменты (с поиском TradingView), сетапы, теги."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import Instrument, Setup, Tag, Trade, note_tags, trade_tags
from ..schemas import DictItemIn, InstrumentIn
from ..services import instruments as instruments_svc, trades as trades_svc
from .deps import SessionDep

router = APIRouter(prefix="/api", tags=["Справочники"])


# --- Инструменты --------------------------------------------------------------


@router.get("/instruments")
def list_instruments(session: Session = SessionDep):
    counts = dict(session.execute(select(Trade.instrument_id, func.count()).group_by(Trade.instrument_id)).all())
    items = session.scalars(select(Instrument).order_by(Instrument.symbol)).all()
    return [{**trades_svc.instrument_out(i), "trades": counts.get(i.id, 0)} for i in items]


@router.get("/instruments/search")
def search_instruments(q: str = "", kind: str | None = Query(default=None, alias="type"), online: bool = True,
                       session: Session = SessionDep):
    """Сначала сохранённые инструменты, затем результаты TradingView (если есть сеть)."""
    local = [trades_svc.instrument_out(i) for i in instruments_svc.local_search(session, q)]
    remote: list[dict] = []
    error = None
    if online and len(q.strip()) >= 1:
        try:
            known = {(i["symbol"], i["exchange"]) for i in local}
            for item in instruments_svc.tv_search(q.strip(), kind)[:40]:
                if (item["symbol"], item["exchange"]) not in known:
                    item["logo_url"] = f"/api/instruments/logo/{item['logo_id']}" if item.get("logo_id") else None
                    item["id"] = None
                    remote.append(item)
        except Exception as exc:
            error = f"Поиск TradingView недоступен ({type(exc).__name__})"
    return {"local": local, "remote": remote, "error": error}


@router.post("/instruments", status_code=201)
def upsert_instrument(data: InstrumentIn, session: Session = SessionDep):
    inst = instruments_svc.upsert(session, data.model_dump())
    session.commit()
    return trades_svc.instrument_out(inst)


@router.put("/instruments/{instrument_id}")
def update_instrument(instrument_id: int, data: InstrumentIn, session: Session = SessionDep):
    inst = session.get(Instrument, instrument_id)
    if inst is None:
        raise HTTPException(404, "Инструмент не найден")
    for k, v in data.model_dump().items():
        setattr(inst, k, v.strip().upper() if k == "symbol" else v)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Такой инструмент уже есть") from None
    return trades_svc.instrument_out(inst)


@router.delete("/instruments/{instrument_id}", status_code=204)
def delete_instrument(instrument_id: int, session: Session = SessionDep):
    inst = session.get(Instrument, instrument_id)
    if inst is None:
        raise HTTPException(404, "Инструмент не найден")
    if session.scalar(select(func.count()).select_from(Trade).where(Trade.instrument_id == instrument_id)):
        raise HTTPException(409, "Инструмент используется в сделках")
    session.delete(inst)
    session.commit()


@router.get("/instruments/logo/{logo_id:path}")
def instrument_logo(logo_id: str):
    path = instruments_svc.get_logo(logo_id)
    if path is None:
        raise HTTPException(404, "Логотип не найден")
    return FileResponse(
        path,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=2592000", "Content-Security-Policy": "script-src 'none'"},
    )


# --- Сетапы и теги ---------------------------------------------------------------


def _dict_routes(model, path: str, title: str, usage):
    @router.get(f"/{path}", name=f"list_{path}")
    def _list(session: Session = SessionDep):
        counts = usage(session)
        return [
            {"id": o.id, "name": o.name, "description": getattr(o, "description", None),
             "color": getattr(o, "color", None), "usage": counts.get(o.id, 0)}
            for o in session.scalars(select(model).order_by(model.name))
        ]

    @router.post(f"/{path}", status_code=201, name=f"create_{path}")
    def _create(data: DictItemIn, session: Session = SessionDep):
        if session.scalar(select(model).where(model.name == data.name.strip())):
            raise HTTPException(409, f"{title} с таким названием уже есть")
        o = model(name=data.name.strip())
        _fill(o, data)
        session.add(o)
        session.commit()
        return {"id": o.id, "name": o.name}

    @router.put(f"/{path}/{{item_id}}", name=f"update_{path}")
    def _update(item_id: int, data: DictItemIn, session: Session = SessionDep):
        o = session.get(model, item_id)
        if o is None:
            raise HTTPException(404, f"{title} не найден")
        o.name = data.name.strip()
        _fill(o, data)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, f"{title} с таким названием уже есть") from None
        return {"id": o.id, "name": o.name}

    @router.delete(f"/{path}/{{item_id}}", status_code=204, name=f"delete_{path}")
    def _delete(item_id: int, session: Session = SessionDep):
        o = session.get(model, item_id)
        if o is None:
            raise HTTPException(404, f"{title} не найден")
        session.delete(o)
        session.commit()


def _fill(o, data: DictItemIn) -> None:
    if hasattr(o, "description"):
        o.description = data.description
    if hasattr(o, "color"):
        o.color = data.color


def _setup_usage(session: Session) -> dict:
    return dict(session.execute(select(Trade.setup_id, func.count()).group_by(Trade.setup_id)).all())


def _tag_usage(session: Session) -> dict:
    a = dict(session.execute(select(trade_tags.c.tag_id, func.count()).group_by(trade_tags.c.tag_id)).all())
    for k, v in session.execute(select(note_tags.c.tag_id, func.count()).group_by(note_tags.c.tag_id)).all():
        a[k] = a.get(k, 0) + v
    return a


_dict_routes(Setup, "setups", "Сетап", _setup_usage)
_dict_routes(Tag, "tags", "Тег", _tag_usage)
