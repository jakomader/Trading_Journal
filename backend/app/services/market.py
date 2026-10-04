"""Рыночные данные для журнала: свечи для графика сделки, последние цены открытых позиций, MAE/MFE.

Источники: T-Invest API (если задан токен; данные в реальном времени) и ISS Мосбиржи (без токена,
бесплатные данные с задержкой до 15 минут). Инструменты вне Мосбиржи без токена не поддерживаются.
"""
from __future__ import annotations

import time as _time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Instrument, Trade
from . import tinvest

MSK = timezone(timedelta(hours=3))
ISS = "https://iss.moex.com/iss"
MOEX_EXCHANGES = {"MOEX", "RUS", "MOEX_BONDS", "FORTS", "MICEX"}
LIVE_TTL = 40.0  # секунд — не чаще одного запроса цены на инструмент

# интервал: (секунд, enum T-Invest, макс. окно запроса T-Invest, код интервала ISS или None)
INTERVALS = {
    "1m": (60, "CANDLE_INTERVAL_1_MIN", timedelta(days=1), 1),
    "5m": (300, "CANDLE_INTERVAL_5_MIN", timedelta(days=7), None),
    "10m": (600, "CANDLE_INTERVAL_10_MIN", timedelta(days=7), 10),
    "15m": (900, "CANDLE_INTERVAL_15_MIN", timedelta(days=21), None),
    "1h": (3600, "CANDLE_INTERVAL_HOUR", timedelta(days=90), 60),
    "1d": (86400, "CANDLE_INTERVAL_DAY", timedelta(days=6 * 365), 24),
}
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
    kind: str  # tinvest | moex
    id: str  # UID T-Invest или SECID Мосбиржи
    label: str


def aware(dt: datetime) -> datetime:
    """Время журнала — локальное без пояса."""
    return dt.astimezone() if dt.tzinfo is None else dt


# ---------------------------------------------------------------------------
# Источник котировок инструмента
# ---------------------------------------------------------------------------


def is_moex(inst: Instrument) -> bool:
    if inst.class_code:  # инструмент из T-Invest: биржа — по классу (СПБ биржи нет в ISS Мосбиржи)
        return tinvest.exchange_for(inst.class_code) == "MOEX"
    return (inst.exchange or "").upper() in MOEX_EXCHANGES


def tinvest_only(inst: Instrument) -> bool:
    """Котировки есть только в T-Invest: инструменты СПБ биржи (вечные фьючерсы, иностранные акции)."""
    return not is_moex(inst) and (bool(inst.tinvest_uid) or (inst.exchange or "").upper().startswith("SPB"))


def _link_tinvest(session: Session, api: tinvest.Client, inst: Instrument) -> None:
    """Найти инструмент журнала в T-Invest по тикеру и запомнить UID и стоимость пункта."""
    for x in api.find(inst.symbol):
        if (tinvest.g(x, "ticker") or "").upper() == inst.symbol.upper() and tinvest.g(x, "uid"):
            uid = tinvest.g(x, "uid")
            other = session.scalar(select(Instrument).where(Instrument.tinvest_uid == uid, Instrument.id != inst.id))
            if other is not None:
                return
            info = api.instrument(uid)
            inst.tinvest_uid = uid
            inst.figi = tinvest.g(info, "figi")
            inst.class_code = tinvest.g(info, "class_code")
            inst.lot = int(tinvest.g(info, "lot") or 1)
            inst.point_value = 1.0
            if tinvest.g(info, "instrument_type") == "futures":
                fut = api.future(uid)
                step = tinvest.num(tinvest.g(fut, "min_price_increment"))
                amount = tinvest.num(tinvest.g(fut, "min_price_increment_amount"))
                if step and amount:
                    inst.point_value = amount / step
            session.commit()
            return


def source_for(session: Session, inst: Instrument, api: tinvest.Client | None = None) -> Source | None:
    if tinvest.get_token(session):
        if not inst.tinvest_uid and (is_moex(inst) or tinvest_only(inst)):
            try:
                own = api is None
                api = api or tinvest.client(session)
                try:
                    _link_tinvest(session, api, inst)
                finally:
                    if own:
                        api.close()
            except tinvest.TInvestError:
                pass
        if inst.tinvest_uid:
            return Source("tinvest", inst.tinvest_uid, "T-Invest")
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


def _tinvest_candles(api: tinvest.Client, uid: str, start: datetime, end: datetime, iv: str) -> list[Candle]:
    _, enum, window, _ = INTERVALS[iv]
    out: list[Candle] = []
    cur = start
    while cur < end:
        nxt = min(cur + window, end)
        for c in api.candles(uid, cur, nxt, enum):
            t = tinvest.ts(tinvest.g(c, "time"))
            out.append(Candle(int(t.timestamp()), tinvest.num(c.get("open")), tinvest.num(c.get("high")),
                              tinvest.num(c.get("low")), tinvest.num(c.get("close"))))
        cur = nxt
    seen, uniq = set(), []
    for c in sorted(out, key=lambda c: c.t):
        if c.t not in seen:
            seen.add(c.t)
            uniq.append(c)
    return uniq


def candles(session: Session, src: Source, start: datetime, end: datetime, iv: str) -> list[Candle]:
    start, end = aware(start), aware(end)
    key = (src.kind, src.id, iv, int(start.timestamp()), int(end.timestamp()))
    hit = _candle_cache.get(key)
    if hit and hit[0] > _time.monotonic():
        return hit[1]
    if src.kind == "tinvest":
        with tinvest.client(session) as api:
            try:
                data = _tinvest_candles(api, src.id, start, end, iv)
            except tinvest.TInvestError as e:
                raise MarketError(str(e)) from e
    else:
        code = INTERVALS[iv][3]
        if code is None:
            raise MarketError(f"Интервал {iv} недоступен на Мосбирже")
        data = _moex_candles(src.id, start, end, code)
    finished = end < datetime.now(timezone.utc) - timedelta(hours=1)
    _candle_cache[key] = (_time.monotonic() + (6 * 3600 if finished else 60), data)
    if len(_candle_cache) > 300:
        _candle_cache.pop(next(iter(_candle_cache)))
    return data


def intervals_for(src: Source) -> list[str]:
    return [k for k, v in INTERVALS.items() if src.kind == "tinvest" or v[3] is not None]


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
    for iv, limit in (("1m", 86400), ("5m", 7 * 86400), ("10m", 7 * 86400), ("1h", 90 * 86400)):
        if span <= limit and iv in intervals_for(src):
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
    out, need_ti, need_moex = {}, [], []
    for s in {(x.kind, x.id): x for x in sources}.values():
        hit = _price_cache.get((s.kind, s.id))
        if hit and hit[0] > now:
            out[(s.kind, s.id)] = hit[1]
        elif s.kind == "tinvest":
            need_ti.append(s)
        else:
            need_moex.append(s)
    errors = []
    if need_ti:
        try:
            with tinvest.client(session) as api:
                for p in api.last_prices([s.id for s in need_ti]):
                    uid = tinvest.g(p, "instrument_uid")
                    price = tinvest.num(tinvest.g(p, "price"))
                    if uid and price:
                        at = tinvest.ts(tinvest.g(p, "time"))
                        out[("tinvest", uid)] = {"price": price, "time": at.isoformat() if at else None, "source": "T-Invest"}
        except tinvest.TInvestError as e:
            errors.append(str(e))
    for s in need_moex:
        try:
            res = _moex_last(s.id)
        except MarketError as e:
            errors.append(str(e))
            continue
        if res:
            out[("moex", s.id)] = {"price": res[0], "time": res[1].isoformat(), "source": "Мосбиржа, задержка до 15 мин"}
    for s in need_ti + need_moex:  # свежие цены — в кэш
        if (s.kind, s.id) in out:
            _price_cache[(s.kind, s.id)] = (now + LIVE_TTL, out[(s.kind, s.id)])
    if errors:
        out[("error", "")] = {"error": errors[0]}
    return out


def unrealized(t: Trade, price: float) -> float:
    """Нереализованный результат открытой позиции в валюте сделки."""
    sign = 1 if t.direction == "long" else -1
    pv = (t.instrument.point_value if t.instrument and t.instrument.point_value else 1.0)
    return sign * (price - (t.entry_price or 0.0)) * (t.volume or 0.0) * pv
