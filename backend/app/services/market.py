"""Рыночные данные для журнала: свечи для графика сделки, последние цены открытых позиций, MAE/MFE.

Источник — ISS Мосбиржи (бесплатно, без ключей; данные с задержкой до 15 минут). Инструменты вне Мосбиржи
не поддерживаются.
"""
from __future__ import annotations

import time as _time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.orm import Session

from ..models import Instrument, Trade

MSK = timezone(timedelta(hours=3))
ISS = "https://iss.moex.com/iss"
MOEX_EXCHANGES = {"MOEX", "RUS", "MOEX_BONDS", "FORTS", "MICEX"}
LIVE_TTL = 40.0  # секунд — не чаще одного запроса цены на инструмент

# интервал: (секунд, код интервала ISS)
INTERVALS = {"1m": (60, 1), "10m": (600, 10), "1h": (3600, 60), "1d": (86400, 24)}
CHART_TARGET = 600  # не больше стольких свечей на графике


class MarketError(Exception):
    pass


@dataclass(frozen=True)
class Candle:
    t: int  # начало свечи, UNIX-время (сек, UTC)
    o: float
    h: float
    l: float  # noqa: E741
    c: float

    def out(self) -> dict:
        return {"t": self.t, "o": self.o, "h": self.h, "l": self.l, "c": self.c}


@dataclass(frozen=True)
class Source:
    kind: str  # moex
    id: str  # SECID Мосбиржи
    label: str


def aware(dt: datetime) -> datetime:
    """Время журнала — локальное без пояса."""
    return dt.astimezone() if dt.tzinfo is None else dt


# ---------------------------------------------------------------------------
# Источник котировок инструмента
# ---------------------------------------------------------------------------


def is_moex(inst: Instrument) -> bool:
    return (inst.exchange or "").upper() in MOEX_EXCHANGES


def source_for(session: Session, inst: Instrument) -> Source | None:
    if is_moex(inst):
        return Source("moex", inst.symbol, "Мосбиржа (ISS, задержка до 15 мин)")
    return None


# ---------------------------------------------------------------------------
# ISS Мосбиржи
# ---------------------------------------------------------------------------

_boards: dict[str, tuple[str, str, str] | None] = {}


def _iss(path: str, params: dict) -> dict:
    try:
        r = httpx.get(f"{ISS}{path}", params={"iss.meta": "off", **params}, timeout=10)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise MarketError(f"Мосбиржа недоступна: {e.__class__.__name__}") from e


def moex_board(secid: str) -> tuple[str, str, str] | None:
    """(engine, market, board) основного режима торгов бумаги."""
    if secid not in _boards:
        data = _iss(f"/securities/{secid}.json", {"iss.only": "boards", "boards.columns": "boardid,market,engine,is_primary"})
        rows = data.get("boards", {}).get("data", [])
        prim = next((r for r in rows if r[3] == 1), None)
        _boards[secid] = (prim[2], prim[1], prim[0]) if prim else None
    return _boards[secid]


def _moex_candles(secid: str, start: datetime, end: datetime, code: int) -> list[Candle]:
    board = moex_board(secid)
    if board is None:
        raise MarketError(f"{secid} не найден на Мосбирже")
    engine, market, boardid = board
    path = f"/engines/{engine}/markets/{market}/boards/{boardid}/securities/{secid}/candles.json"
    s, e = start.astimezone(MSK), end.astimezone(MSK)
    out: list[Candle] = []
    pos = 0
    for _ in range(100):
        data = _iss(path, {"from": s.strftime("%Y-%m-%d %H:%M:%S"), "till": e.strftime("%Y-%m-%d %H:%M:%S"),
                           "interval": code, "start": pos})
        rows = data.get("candles", {}).get("data", [])
        for o, c, h, lo, _v, _vol, begin, _end in rows:
            t = datetime.strptime(begin, "%Y-%m-%d %H:%M:%S").replace(tzinfo=MSK)
            out.append(Candle(int(t.timestamp()), o, h, lo, c))
        if len(rows) < 500:
            break
        pos += len(rows)
    return out


def _moex_last(secid: str) -> tuple[float, datetime] | None:
    board = moex_board(secid)
    if board is None:
        return None
    engine, market, boardid = board
    data = _iss(f"/engines/{engine}/markets/{market}/boards/{boardid}/securities/{secid}.json",
                {"iss.only": "marketdata", "marketdata.columns": "LAST,SYSTIME"})
    rows = data.get("marketdata", {}).get("data", [])
    if not rows or rows[0][0] is None:
        return None
    last, systime = rows[0]
    at = datetime.strptime(systime, "%Y-%m-%d %H:%M:%S").replace(tzinfo=MSK) if systime else datetime.now(MSK)
    return float(last), at


# ---------------------------------------------------------------------------
# Свечи
# ---------------------------------------------------------------------------

_candle_cache: dict[tuple, tuple[float, list[Candle]]] = {}


def candles(session: Session, src: Source, start: datetime, end: datetime, iv: str) -> list[Candle]:
    start, end = aware(start), aware(end)
    key = (src.kind, src.id, iv, int(start.timestamp()), int(end.timestamp()))
    hit = _candle_cache.get(key)
    if hit and hit[0] > _time.monotonic():
        return hit[1]
    data = _moex_candles(src.id, start, end, INTERVALS[iv][1])
    finished = end < datetime.now(timezone.utc) - timedelta(hours=1)
    _candle_cache[key] = (_time.monotonic() + (6 * 3600 if finished else 60), data)
    if len(_candle_cache) > 300:
        _candle_cache.pop(next(iter(_candle_cache)))
    return data


def intervals_for(src: Source) -> list[str]:
    return list(INTERVALS)


def chart_window(src: Source, entry: datetime, exit_: datetime | None) -> tuple[str, datetime, datetime]:
    """Интервал и окно графика: сделка целиком с запасом по краям, не больше CHART_TARGET свечей."""
    entry = aware(entry)
    end = aware(exit_) if exit_ else datetime.now(timezone.utc)
    span = max((end - entry).total_seconds(), 60.0)
    options = intervals_for(src)
    for iv in options:
        sec = INTERVALS[iv][0]
        pad = max(span * 0.6, 40 * sec)
        if (span + 2 * pad) / sec <= CHART_TARGET:
            break
    sec = INTERVALS[iv][0]
    pad = timedelta(seconds=max(span * 0.6, 40 * sec))
    right = min(end + pad, datetime.now(timezone.utc))
    return iv, entry - pad, right


def excursion_interval(src: Source, entry: datetime, exit_: datetime) -> str:
    """Самые мелкие свечи, которыми сделку можно покрыть без лишних запросов."""
    span = (aware(exit_) - aware(entry)).total_seconds()
    for iv, limit in (("1m", 86400), ("10m", 7 * 86400), ("1h", 90 * 86400)):
        if span <= limit:
            return iv
    return "1d"


# ---------------------------------------------------------------------------
# MAE / MFE
# ---------------------------------------------------------------------------


def excursion(cs: list[Candle], entry: datetime, exit_: datetime, entry_price: float, direction: str,
              interval_sec: int) -> tuple[float, float] | None:
    """(MAE, MFE) в единицах цены: насколько цена уходила против позиции и в её сторону.
    Берутся свечи, пересекающиеся со временем сделки (точность — размер свечи)."""
    a, b = aware(entry).timestamp(), aware(exit_).timestamp()
    sel = [c for c in cs if c.t + interval_sec > a and c.t <= b]
    if not sel:
        return None
    hi, lo = max(c.h for c in sel), min(c.l for c in sel)
    if direction == "long":
        return max(entry_price - lo, 0.0), max(hi - entry_price, 0.0)
    return max(hi - entry_price, 0.0), max(entry_price - lo, 0.0)


def compute_excursion(session: Session, t: Trade, src: Source | None = None) -> bool:
    if t.status != "closed" or not t.exit_at or t.entry_price is None or t.instrument is None or t.exit_at <= t.entry_at:
        return False
    src = src or source_for(session, t.instrument)
    if src is None:
        return False
    iv = excursion_interval(src, t.entry_at, t.exit_at)
    sec = INTERVALS[iv][0]
    start = aware(t.entry_at) - timedelta(seconds=sec)
    cs = candles(session, src, start, aware(t.exit_at) + timedelta(seconds=sec), iv)
    res = excursion(cs, t.entry_at, t.exit_at, t.entry_price, t.direction, sec)
    if res is None:
        return False
    t.mae, t.mfe = round(res[0], 8), round(res[1], 8)
    t.excursion_at = datetime.now()
    return True


# ---------------------------------------------------------------------------
# Последние цены (кэш LIVE_TTL секунд)
# ---------------------------------------------------------------------------

_price_cache: dict[tuple[str, str], tuple[float, dict]] = {}


def last_prices(session: Session, sources: list[Source]) -> dict[tuple[str, str], dict]:
    now = _time.monotonic()
    out, need = {}, []
    for s in {(x.kind, x.id): x for x in sources}.values():
        hit = _price_cache.get((s.kind, s.id))
        if hit and hit[0] > now:
            out[(s.kind, s.id)] = hit[1]
        else:
            need.append(s)
    errors = []
    for s in need:
        try:
            res = _moex_last(s.id)
        except MarketError as e:
            errors.append(str(e))
            continue
        if res:
            out[(s.kind, s.id)] = {"price": res[0], "time": res[1].isoformat(), "source": "Мосбиржа, задержка до 15 мин"}
            _price_cache[(s.kind, s.id)] = (now + LIVE_TTL, out[(s.kind, s.id)])
    if errors:
        out[("error", "")] = {"error": errors[0]}
    return out


def unrealized(t: Trade, price: float) -> float:
    """Нереализованный результат открытой позиции в валюте сделки."""
    sign = 1 if t.direction == "long" else -1
    return sign * (price - (t.entry_price or 0.0)) * (t.volume or 0.0)
