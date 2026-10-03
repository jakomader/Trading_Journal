"""Курс USD/RUB ЦБ РФ с кэшем в БД и запасным курсом из настроек."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

import httpx
from sqlalchemy.orm import Session

from .. import config
from ..models import FxRate


@dataclass
class RateResult:
    rate: float
    source: str  # cbr | default
    cbr_date: date | None = None
    warning: str | None = None


def parse_cbr_xml(content: bytes, char_code: str = "USD") -> tuple[float, date | None]:
    root = ET.fromstring(content)
    cbr_date = None
    if root.get("Date"):
        cbr_date = datetime.strptime(root.get("Date"), "%d.%m.%Y").date()
    for v in root.findall("Valute"):
        if v.findtext("CharCode") == char_code:
            value = float(v.findtext("Value").replace(",", "."))
            nominal = float(v.findtext("Nominal") or 1)
            return value / nominal, cbr_date
    raise ValueError(f"В ответе ЦБ нет валюты {char_code}")


def _http_fetch(d: date) -> bytes:
    resp = httpx.get(
        config.CBR_URL,
        params={"date_req": d.strftime("%d/%m/%Y")},
        timeout=config.CBR_TIMEOUT,
        headers={"User-Agent": "trading-journal/1.0"},
    )
    resp.raise_for_status()
    return resp.content


# Подменяется в тестах, чтобы не ходить в сеть.
fetcher: Callable[[date], bytes] = _http_fetch


def get_usd_rate(session: Session, d: date, default_rate: float) -> RateResult:
    cached = session.get(FxRate, d)
    if cached is not None:
        return RateResult(cached.rate, "cbr", cached.cbr_date)
    try:
        rate, cbr_date = parse_cbr_xml(fetcher(d))
    except Exception as exc:  # сеть, формат, таймаут
        return RateResult(
            float(default_rate),
            "default",
            None,
            f"Курс ЦБ на {d:%d.%m.%Y} недоступен ({type(exc).__name__}); "
            f"использован курс по умолчанию {default_rate:g} ₽",
        )
    # Курс на сегодня и будущие даты может ещё измениться — не кэшируем.
    if d < date.today():
        session.merge(FxRate(date=d, rate=rate, cbr_date=cbr_date))
        session.flush()
    return RateResult(rate, "cbr", cbr_date)
