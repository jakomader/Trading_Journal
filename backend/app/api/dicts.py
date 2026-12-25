"""Справочники: инструменты (с поиском TradingView), сетапы, теги."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import (
    Instrument,
    Setup,
    Tag,
    Trade,
    TradeAttr,
    note_tags,
    trade_executions,
    trade_tags,
)
from ..schemas import DictItemIn, InstrumentIn, TradeAttrIn
from ..services import instruments as instruments_svc
from ..services import trades as trades_svc
from .deps import SessionDep

router = APIRouter(prefix="/api", tags=["Справочники"])


# Инструменты


@router.get("/instruments")
def list_instruments(session: Session = SessionDep):
    counts = dict(
        session.execute(
            select(Trade.instrument_id, func.count()).group_by(Trade.instrument_id)
        ).all()
    )
    items = session.scalars(select(Instrument).order_by(Instrument.symbol)).all()
    return [{**trades_svc.instrument_out(i), "trades": counts.get(i.id, 0)} for i in items]


@router.get("/instruments/search")
def search_instruments(
    q: str = "",
    kind: str | None = Query(default=None, alias="type"),
    online: bool = True,
    session: Session = SessionDep,
):
    """Сначала сохранённые инструменты, затем результаты TradingView (если есть сеть)."""
    local = [trades_svc.instrument_out(i) for i in instruments_svc.local_search(session, q)]
    remote: list[dict] = []
    error = None
    if online and len(q.strip()) >= 1:
        try:
            known = {(i["symbol"], i["exchange"]) for i in local}
            for item in instruments_svc.tv_search(q.strip(), kind)[:40]:
                if (item["symbol"], item["exchange"]) not in known:
                    item["logo_url"] = (
                        f"/api/instruments/logo/{item['logo_id']}" if item.get("logo_id") else None
                    )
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
    if session.scalar(
        select(func.count()).select_from(Trade).where(Trade.instrument_id == instrument_id)
    ):
        raise HTTPException(409, "Инструмент используется в сделках")
    session.delete(inst)
    session.commit()


@router.post("/instruments/{instrument_id}/favorite")
def toggle_favorite(instrument_id: int, session: Session = SessionDep):
    """Избранное (Watchlist в Notion): такие инструменты первыми в выборе."""
    inst = session.get(Instrument, instrument_id)
    if inst is None:
        raise HTTPException(404, "Инструмент не найден")
    inst.favorite = not inst.favorite
    session.commit()
    return trades_svc.instrument_out(inst)


@router.get("/instruments/logo/{logo_id:path}")
def instrument_logo(logo_id: str):
    path = instruments_svc.get_logo(logo_id)
    if path is None:
        raise HTTPException(404, "Логотип не найден")
    return FileResponse(
        path,
        media_type="image/svg+xml",
        headers={
            "Cache-Control": "public, max-age=2592000",
            "Content-Security-Policy": "script-src 'none'",
        },
    )


# Сетапы и теги


def _dict_routes(model, path: str, title: str, usage):
    @router.get(f"/{path}", name=f"list_{path}")
    def _list(session: Session = SessionDep):
        counts = usage(session)
        return [
            {
                "id": o.id,
                "name": o.name,
                "description": getattr(o, "description", None),
                "color": getattr(o, "color", None),
                "rules": getattr(o, "rules", None) or [],
                "manage_rules": getattr(o, "manage_rules", None) or [],
                "version": getattr(o, "version", None),
                "history": getattr(o, "history", None) or [],
                "kind": getattr(o, "kind", None),
                "usage": counts.get(o.id, 0),
            }
            for o in session.scalars(select(model).order_by(model.name))
        ]

    @router.post(f"/{path}", status_code=201, name=f"create_{path}")
    def _create(data: DictItemIn, session: Session = SessionDep):
        if session.scalar(select(model).where(model.name == data.name.strip())):
            raise HTTPException(409, f"{title} с таким названием уже есть")
        obj = model(name=data.name.strip())
        _fill(obj, data)
        session.add(obj)
        session.commit()
        return {"id": obj.id, "name": obj.name}

    @router.put(f"/{path}/{{item_id}}", name=f"update_{path}")
    def _update(item_id: int, data: DictItemIn, session: Session = SessionDep):
        obj = session.get(model, item_id)
        if obj is None:
            raise HTTPException(404, f"{title} не найден")
        obj.name = data.name.strip()
        _fill(obj, data)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, f"{title} с таким названием уже есть") from None
        return {"id": obj.id, "name": obj.name}

    @router.delete(f"/{path}/{{item_id}}", status_code=204, name=f"delete_{path}")
    def _delete(item_id: int, session: Session = SessionDep):
        obj = session.get(model, item_id)
        if obj is None:
            raise HTTPException(404, f"{title} не найден")
        session.delete(obj)
        session.commit()


def _fill(obj, data: DictItemIn) -> None:
    if hasattr(obj, "description"):
        obj.description = data.description
    if hasattr(obj, "color"):
        obj.color = data.color
    if hasattr(obj, "rules") and (data.rules is not None or data.manage_rules is not None):
        rules = (
            [r.strip() for r in data.rules if r.strip()] or None
            if data.rules is not None
            else obj.rules
        )
        manage = (
            [r.strip() for r in data.manage_rules if r.strip()] or None
            if data.manage_rules is not None
            else obj.manage_rules
        )
        if (rules, manage) != (obj.rules, obj.manage_rules) and obj.id is not None:
            # правила меняются после того, как по ним отмечали сделки, - новая версия, прежняя сохраняется
            from sqlalchemy.orm import object_session

            used = object_session(obj).scalar(
                select(func.count(Trade.id)).where(
                    Trade.setup_id == obj.id, Trade.setup_version == (obj.version or 1)
                )
            )
            if used:
                obj.history = [
                    *(obj.history or []),
                    {
                        "version": obj.version or 1,
                        "rules": obj.rules or [],
                        "manage_rules": obj.manage_rules or [],
                        "until": datetime.now().replace(microsecond=0).isoformat(),
                    },
                ]
                obj.version = (obj.version or 1) + 1
        obj.rules, obj.manage_rules = rules, manage
    if hasattr(obj, "kind"):
        obj.kind = data.kind


def _setup_usage(session: Session) -> dict:
    return dict(
        session.execute(select(Trade.setup_id, func.count()).group_by(Trade.setup_id)).all()
    )


def _tag_usage(session: Session) -> dict:
    a = dict(
        session.execute(
            select(trade_tags.c.tag_id, func.count()).group_by(trade_tags.c.tag_id)
        ).all()
    )
    for k, v in session.execute(
        select(note_tags.c.tag_id, func.count()).group_by(note_tags.c.tag_id)
    ).all():
        a[k] = a.get(k, 0) + v
    return a


_dict_routes(Setup, "setups", "Сетап", _setup_usage)
_dict_routes(Tag, "tags", "Тег", _tag_usage)


# Таймфреймы, стили, модели входа

ATTR_KINDS = ("timeframe", "style", "execution")


def _kind(kind: str) -> str:
    if kind not in ATTR_KINDS:
        raise HTTPException(404, "Неизвестный справочник")
    return kind


def _attr_usage(session: Session, kind: str) -> dict:
    if kind == "execution":
        query = select(trade_executions.c.attr_id, func.count()).group_by(
            trade_executions.c.attr_id
        )
    else:
        col = Trade.timeframe_id if kind == "timeframe" else Trade.style_id
        query = select(col, func.count()).group_by(col)
    return dict(session.execute(query).all())


@router.get("/attrs")
def all_attrs(session: Session = SessionDep):
    out = {k: [] for k in ATTR_KINDS}
    for attr in session.scalars(
        select(TradeAttr).order_by(TradeAttr.kind, TradeAttr.position, TradeAttr.name)
    ):
        out.setdefault(attr.kind, []).append({"id": attr.id, "name": attr.name})
    return out


@router.get("/attrs/{kind}")
def list_attrs(kind: str, session: Session = SessionDep):
    usage = _attr_usage(session, _kind(kind))
    items = session.scalars(
        select(TradeAttr).where(TradeAttr.kind == kind).order_by(TradeAttr.position, TradeAttr.name)
    )
    return [
        {
            "id": a.id,
            "name": a.name,
            "usage": usage.get(a.id, 0),
            "description": None,
            "color": None,
        }
        for a in items
    ]


@router.post("/attrs/{kind}", status_code=201)
def create_attr(kind: str, data: TradeAttrIn, session: Session = SessionDep):
    attr = trades_svc.get_attr(session, _kind(kind), data.name)
    session.commit()
    return {"id": attr.id, "name": attr.name}


@router.put("/attrs/{kind}/{attr_id}")
def rename_attr(kind: str, attr_id: int, data: TradeAttrIn, session: Session = SessionDep):
    attr = session.get(TradeAttr, attr_id)
    if attr is None or attr.kind != _kind(kind):
        raise HTTPException(404, "Значение не найдено")
    attr.name = data.name.strip()
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Такое значение уже есть") from None
    return {"id": attr.id, "name": attr.name}


@router.delete("/attrs/{kind}/{attr_id}", status_code=204)
def delete_attr(kind: str, attr_id: int, session: Session = SessionDep):
    attr = session.get(TradeAttr, attr_id)
    if attr is None or attr.kind != _kind(kind):
        raise HTTPException(404, "Значение не найдено")
    session.delete(attr)
    session.commit()
