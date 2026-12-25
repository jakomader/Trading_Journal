"""Инструменты: поиск по локальному справочнику и TradingView, кэш логотипов."""

from __future__ import annotations

import re
from pathlib import Path

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import config
from ..models import Instrument, Trade

TV_SEARCH_URL = "https://symbol-search.tradingview.com/symbol_search/v3/"
TV_LOGO_URL = "https://s3-symbol-logo.tradingview.com/{logo_id}.svg"
TV_HEADERS = {
    "Origin": "https://www.tradingview.com",
    "Referer": "https://www.tradingview.com/",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36",
}
SEARCH_TYPES = {"stock", "crypto", "forex", "futures", "index", "bond", "fund", "cfd"}
LOGO_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-/]*$", re.I)


def _strip_em(s: str | None) -> str | None:
    return re.sub(r"</?em>", "", s) if s else s


def parse_tv_item(item: dict) -> dict:
    logo = (
        item.get("logoid")
        or item.get("base-currency-logoid")
        or (item.get("logo") or {}).get("logoid")
    )
    exchange = item.get("source_id") or item.get("exchange")
    if exchange == "RUS":
        exchange = "MOEX"
    return {
        "symbol": _strip_em(item.get("symbol")),
        "exchange": exchange,
        "description": _strip_em(item.get("description")),
        "type": item.get("type"),
        "currency": item.get("currency_code"),
        "logo_id": logo,
        "country": item.get("country"),
        "source": "tradingview",
    }


def tv_search(text: str, search_type: str | None = None, timeout: float = 4.0) -> list[dict]:
    params = {
        "text": text,
        "hl": "0",
        "exchange": "",
        "lang": "ru",
        "search_type": search_type if search_type in SEARCH_TYPES else "undefined",
        "domain": "production",
        "sort_by_country": "RU",
    }
    resp = httpx.get(TV_SEARCH_URL, params=params, headers=TV_HEADERS, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    items = data.get("symbols", data) if isinstance(data, dict) else data
    out, seen = [], set()
    for item in items:
        parsed = parse_tv_item(item)
        key = (parsed["symbol"], parsed["exchange"])
        if parsed["symbol"] and key not in seen:
            seen.add(key)
            out.append(parsed)
    return out


def local_search(session: Session, text: str, limit: int = 20) -> list[Instrument]:
    query = select(Instrument)
    if text:
        like = f"%{text.upper()}%"
        query = query.where(
            or_(
                func.upper(Instrument.symbol).like(like),
                func.upper(Instrument.description).like(like),
            )
        )
    # Сначала часто используемые
    usage = (
        select(Trade.instrument_id, func.count().label("n"))
        .group_by(Trade.instrument_id)
        .subquery()
    )
    query = query.outerjoin(usage, usage.c.instrument_id == Instrument.id).order_by(
        Instrument.favorite.desc(), func.coalesce(usage.c.n, 0).desc(), Instrument.symbol
    )
    return list(session.scalars(query.limit(limit)))


def upsert(session: Session, data: dict) -> Instrument:
    symbol = data["symbol"].strip().upper()
    exchange = data.get("exchange") or None
    obj = session.scalar(
        select(Instrument).where(Instrument.symbol == symbol, Instrument.exchange == exchange)
    )
    if obj is None and exchange:
        # Тикер без биржи (например, из импорта Excel) - дополняем данными TradingView
        obj = session.scalar(
            select(Instrument).where(Instrument.symbol == symbol, Instrument.exchange.is_(None))
        )
    if obj is None:
        obj = Instrument(symbol=symbol)
        session.add(obj)
    for k in ("exchange", "description", "type", "currency", "logo_id", "country", "source"):
        if data.get(k):
            setattr(obj, k, data[k])
    session.flush()
    return obj


def logo_path(logo_id: str) -> Path | None:
    if not LOGO_ID_RE.match(logo_id) or ".." in logo_id:
        return None
    return config.MEDIA_DIR / "logos" / f"{logo_id.replace('/', '__')}.svg"


def get_logo(logo_id: str) -> Path | None:
    """Логотип из локального кэша; при отсутствии - скачать с TradingView."""
    path = logo_path(logo_id)
    if path is None:
        return None
    if path.exists():
        return path
    try:
        resp = httpx.get(TV_LOGO_URL.format(logo_id=logo_id), headers=TV_HEADERS, timeout=4.0)
        resp.raise_for_status()
        if b"<svg" not in resp.content[:2000]:
            return None
    except Exception:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(resp.content)
    return path
