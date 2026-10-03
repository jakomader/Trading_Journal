"""Чтение эталонной книги Excel: вводимые данные и кэшированные результаты формул."""
from __future__ import annotations

from datetime import datetime
from functools import lru_cache

import openpyxl

from app import calc
from app.config import SAMPLE_XLSX
from app.services.parsing import norm_header


@lru_cache
def workbook():
    return openpyxl.load_workbook(SAMPLE_XLSX, data_only=True)


def sheet_records(name: str) -> list[dict]:
    """Строки листа как словари {нормализованный заголовок: значение}."""
    ws = workbook()[name]
    headers = [norm_header(c.value) for c in ws[1]]
    out = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if all(v is None or v == "" for v in row[:3]):
            continue
        out.append(dict(zip(headers, row)))
    return out


def label_value(sheet: str, label_start: str):
    ws = workbook()[sheet]
    for row in ws.iter_rows(min_row=1, max_col=2, values_only=True):
        if isinstance(row[0], str) and row[0].startswith(label_start):
            return row[1]
    raise KeyError(label_start)


def settings() -> calc.CalcSettings:
    return calc.CalcSettings(
        initial_deposit=float(label_value("Дашборд", "Начальный депозит")),
        limit_day=float(label_value("Лимиты", "Макс. убыток за день")),
        limit_week=float(label_value("Лимиты", "Макс. убыток за неделю")),
        limit_quarter=float(label_value("Лимиты", "Макс. убыток за квартал")),
        goal_week=float(label_value("Цели", "Целевая доходность в неделю")),
        goal_year=float(label_value("Цели", "Целевая доходность в год")),
    )


def default_rate() -> float:
    return float(label_value("Дашборд", "Курс USD/RUB по умолчанию"))


def journal() -> list[dict]:
    return [r for r in sheet_records("Журнал сделок") if isinstance(r.get("дата"), datetime)]


def trades() -> list[calc.TradeIn]:
    out = []
    for i, r in enumerate(journal(), start=1):
        manual = r.get("курсusd/rub(дляusd)")
        rate = calc.conversion_rate(r["валютасделки"], "RUB", manual or default_rate())
        out.append(
            calc.TradeIn(
                id=i,
                entry_at=r["дата"],
                currency=r["валютасделки"],
                fx_rate=rate,
                risk_pct=r["риск,%отдепозита"],
                pnl=r["результатp&l(ввалютесделки)"],
                commission=r["комиссия(ввалютесделки)"] or 0.0,
                plan_followed=r["соблюдениеплана"] == "Да",
                instrument=r["инструмент"],
                setup=r["сетап"],
                direction="long" if r["направление"] == "Лонг" else "short",
            )
        )
    return out
