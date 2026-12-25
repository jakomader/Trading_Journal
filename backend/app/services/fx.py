"""Курс USD/RUB ЦБ РФ: кэш в БД, диапазонные запросы, запасной курс из настроек.

USDT считается равным USD (1:1), поэтому для любых пересчётов нужен только курс USD/RUB.
"""

from __future__ import annotations

import time as _time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..models import FxRate

CBR_USD_ID = "R01235"
DYNAMIC_URL = "https://www.cbr.ru/scripts/XML_dynamic.asp"


@dataclass
class RateResult:
    rate: float
    source: str  # cbr | default
    cbr_date: date | None = None
    warning: str | None = None


def parse_cbr_xml(content: bytes, char_code: str = "USD") -> tuple[float, date | None]:
    """Разбор XML_daily.asp."""
    root = ET.fromstring(content)
    cbr_date = datetime.strptime(root.get("Date"), "%d.%m.%Y").date() if root.get("Date") else None
    for v in root.findall("Valute"):
        if v.findtext("CharCode") == char_code:
            value = float(v.findtext("Value").replace(",", "."))
            return value / float(v.findtext("Nominal") or 1), cbr_date
    raise ValueError(f"В ответе ЦБ нет валюты {char_code}")


def parse_dynamic_xml(content: bytes) -> list[tuple[date, float]]:
    """Разбор XML_dynamic.asp: [(дата, курс)]."""
    root = ET.fromstring(content)
    out = []
    for rec in root.findall("Record"):
        day = datetime.strptime(rec.get("Date"), "%d.%m.%Y").date()
        value = float(rec.findtext("Value").replace(",", "."))
        out.append((day, value / float(rec.findtext("Nominal") or 1)))
    return sorted(out)


def _http_range(d1: date, d2: date) -> bytes:
    resp = httpx.get(
        DYNAMIC_URL,
        params={
            "date_req1": d1.strftime("%d/%m/%Y"),
            "date_req2": d2.strftime("%d/%m/%Y"),
            "VAL_NM_RQ": CBR_USD_ID,
        },
        timeout=config.CBR_TIMEOUT,
        headers={"User-Agent": "trading-journal/1.0"},
    )
    resp.raise_for_status()
    return resp.content


# Подменяется в тестах, чтобы не ходить в сеть.
fetch_range: Callable[[date, date], bytes] = _http_range


def _store(session: Session, records: list[tuple[date, float]], d1: date, d2: date) -> None:
    """Сохранить официальные курсы и «псевдонимы» для выходных/праздников внутри [d1, d2]."""
    today = date.today()
    by_date = dict(records)
    last: tuple[date, float] | None = None
    # курс, действовавший до начала диапазона, нужен для первых выходных дней
    prev = session.scalar(select(FxRate).where(FxRate.date < d1).order_by(FxRate.date.desc()))
    if prev is not None:
        last = (prev.cbr_date or prev.date, prev.rate)
    cur = d1
    while cur <= d2:
        if cur in by_date:
            last = (cur, by_date[cur])
        if last is not None and (cur < today or cur in by_date):
            session.merge(FxRate(date=cur, rate=last[1], cbr_date=last[0]))
        cur += timedelta(days=1)
    session.flush()


def sync_range(session: Session, d1: date, d2: date) -> int:
    """Загрузить курсы за диапазон одним запросом. Возвращает число официальных записей."""
    records = parse_dynamic_xml(fetch_range(d1 - timedelta(days=14), d2))
    _store(session, records, d1 - timedelta(days=14), d2)
    return len(records)


def get_usd_rate(session: Session, day: date, default_rate: float) -> RateResult:
    """Курс USD/RUB на дату: кэш → ЦБ (за 2 недели до даты) → курс по умолчанию с предупреждением."""
    cached = session.get(FxRate, day)
    if cached is not None:
        return RateResult(cached.rate, "cbr", cached.cbr_date)
    try:
        records = parse_dynamic_xml(fetch_range(day - timedelta(days=14), day))
        if not records:
            raise ValueError("пустой ответ")
        _store(session, records, day - timedelta(days=14), day)
        rec = max((r for r in records if r[0] <= day), default=None)
        if rec is None:
            raise ValueError("нет курса на дату")
        return RateResult(rec[1], "cbr", rec[0])
    except Exception as exc:  # сеть, формат, таймаут
        return RateResult(
            float(default_rate),
            "default",
            None,
            f"Курс ЦБ на {day:%d.%m.%Y} недоступен ({type(exc).__name__}); "
            f"использован курс по умолчанию {default_rate:g} ₽",
        )


def cached_rate(session: Session, day: date, default_rate: float) -> float:
    """Курс из кэша без обращения к сети: ближайший известный на дату или раньше."""
    rec = session.scalar(select(FxRate).where(FxRate.date <= day).order_by(FxRate.date.desc()))
    return rec.rate if rec is not None else float(default_rate)


_current: dict[str, tuple[float, RateResult]] = {}


def current_usd_rate(session: Session, default_rate: float) -> RateResult:
    """Текущий курс (на сегодня), с кэшем в памяти на час."""
    hit = _current.get("usd")
    if hit and _time.time() - hit[0] < 3600:
        return hit[1]
    res = get_usd_rate(session, date.today(), default_rate)
    if res.source == "default":
        rec = session.scalar(select(FxRate).order_by(FxRate.date.desc()))
        if rec is not None:
            res = RateResult(
                rec.rate,
                "cbr",
                rec.cbr_date,
                f"Нет связи с ЦБ — последний известный курс на {rec.date:%d.%m.%Y}",
            )
    else:
        _current["usd"] = (_time.time(), res)
    return res
