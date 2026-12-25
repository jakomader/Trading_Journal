"""Данные и листы выгрузки.

Листы исходной книги заполняет services/report.py по шаблону; здесь - значения строк журнала и периодов,
дополнительные листы (разбивки, графики, счета, движения средств, заметки, справочники, курсы ЦБ) и CSV.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, time

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.drawing.image import Image as XLImage
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from PIL import Image as PILImage
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, config
from ..models import FxRate, Instrument, Note, NoteTemplate, Setup, Tag, TradeAttr
from . import settings as settings_svc
from . import trades as trades_svc

# Оформление (как в исходной книге)

HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
HEAD_FONT = Font(bold=True, color="FFFFFF")
SECTION_FONT = Font(bold=True, size=12, color="1F4E78")
TITLE_FONT = Font(bold=True, size=16, color="1F4E78")
INPUT_FONT = Font(color="0000FF")
POS_FILL = PatternFill("solid", fgColor="E2F0D9")
NEG_FILL = PatternFill("solid", fgColor="FBE2E2")
WARN_FILL = PatternFill("solid", fgColor="FFF2CC")
LINK_FONT = Font(color="2F6FED", underline="single")
WRAP = Alignment(wrap_text=True, vertical="center")
TOP = Alignment(wrap_text=True, vertical="top")

CCY_SIGN = {"RUB": "₽", "USD": "$", "USDT": "USDT"}
PCT = "0.00%"
PCT1 = "0.0%"
NUM = "#,##0.########"
DATE = "dd.mm.yyyy"
DATETIME = "dd.mm.yyyy hh:mm"
R_FMT = '0.00" R"'

DIRECTION_RU = {"long": "Лонг", "short": "Шорт"}
TRADE_STATUS_RU = {"closed": "Закрыта", "open": "Открыта", "missed": "Пропущена"}
LIMIT_RU = {
    calc.STATUS_OK: "✅ В норме",
    calc.STATUS_NEAR: "⚠ Близко к лимиту",
    calc.STATUS_STOP: "⛔ Превышен — стоп",
}
GOAL_RU = {
    calc.GOAL_ABOVE: "✓ Выше цели",
    calc.GOAL_NEAR: "≈ Около цели",
    calc.GOAL_BELOW: "↓ Ниже цели",
}
FX_SOURCE_RU = {
    "fixed": "без пересчёта",
    "manual": "вручную",
    "cbr": "ЦБ РФ",
    "default": "по умолчанию",
}
KIND_RU = {
    "entry": "Вход",
    "exit": "Выход",
    "htf": "Старший ТФ",
    "other": "Другое",
    "note": "Заметка",
}
FLOW_RU = {"deposit": "Пополнение", "withdrawal": "Вывод", "payout": "Выплата"}

IMG_MAX_SIDE = 1400  # разрешение картинки внутри книги (при открытии можно увеличить)
IMG_BOX = (480, 230)  # размер в ячейке, px


def money_fmt(ccy: str) -> str:
    s = CCY_SIGN.get(ccy, ccy)
    if ccy == "USD":
        return '"$"#,##0.00;\\-"$"#,##0.00'
    return f'#,##0.00" {s}";\\-#,##0.00" {s}"'


def media_url(rel: str) -> str:
    return f"http://{config.HOST}:{config.PORT}/media/{rel}"


@dataclass
class Ctx:
    """Всё, что нужно для выгрузки текущего вида (счёт/валюта/фильтры)."""

    session: Session
    ledger: trades_svc.Ledger
    rows: list[calc.Row]
    others: list[calc.TradeIn]
    filters_text: str
    window: int = 20

    @property
    def ccy(self) -> str:
        return self.ledger.currency

    @property
    def sign(self) -> str:
        return CCY_SIGN.get(self.ccy, self.ccy)

    @property
    def money(self) -> str:
        return money_fmt(self.ccy)

    @property
    def multi(self) -> bool:
        return self.ledger.is_combined and len(self.ledger.accounts) > 1

    def h(self, text: str) -> str:
        """Заголовок исходной книги с подстановкой валюты вместо ₽."""
        return text.replace("₽", self.sign)


# Помощники записи


def header_row(ws: Worksheet, titles: list[str], row: int = 1, height: float = 45) -> None:
    for j, title in enumerate(titles, start=1):
        cell = ws.cell(row=row, column=j, value=title)
        cell.fill, cell.font, cell.alignment = HEAD_FILL, HEAD_FONT, WRAP
    ws.row_dimensions[row].height = height


def write_table(
    ws: Worksheet,
    titles: list[str],
    data: list[list],
    fmts: list[str | None] | None = None,
    start_row: int = 1,
    widths: list[float] | None = None,
    filter_: bool = True,
) -> int:
    """Таблица с шапкой; возвращает номер последней строки."""
    header_row(ws, titles, start_row, 45 if any("\n" in t for t in titles) else 30)
    for i, values in enumerate(data, start=start_row + 1):
        for j, v in enumerate(values, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            if fmts and j <= len(fmts) and fmts[j - 1] and v is not None and not isinstance(v, str):
                cell.number_format = fmts[j - 1]
    last = start_row + len(data)
    if start_row == 1:
        ws.freeze_panes = "B2"
        if filter_ and data:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(titles))}{last}"
    for j, title in enumerate(titles, start=1):
        auto = max(9, min(28, max(len(x) for x in title.split("\n")) + 2))
        w = widths[j - 1] if widths and j <= len(widths) else auto
        dim = ws.column_dimensions[get_column_letter(j)]
        dim.width = w if start_row == 1 or widths else max(dim.width or 0, w)
    return last


def pnl_colors(ws: Worksheet, rng: str) -> None:
    ws.conditional_formatting.add(
        rng, CellIsRule(operator="greaterThan", formula=["0"], font=Font(color="0B7D0B"))
    )
    ws.conditional_formatting.add(
        rng, CellIsRule(operator="lessThan", formula=["0"], font=Font(color="C52F2F"))
    )


def status_colors(ws: Worksheet, rng: str) -> None:
    first = rng.split(":")[0]
    ws.conditional_formatting.add(
        rng, FormulaRule(formula=[f'ISNUMBER(SEARCH("⛔",{first}))'], fill=NEG_FILL)
    )
    ws.conditional_formatting.add(
        rng, FormulaRule(formula=[f'ISNUMBER(SEARCH("⚠",{first}))'], fill=WARN_FILL)
    )
    ws.conditional_formatting.add(
        rng, FormulaRule(formula=[f'ISNUMBER(SEARCH("✅",{first}))'], fill=POS_FILL)
    )


def section(ws: Worksheet, row: int, title: str) -> int:
    ws.cell(row=row, column=1, value=title).font = SECTION_FONT
    return row + 1


def kv(
    ws: Worksheet, row: int, label: str, value, fmt: str | None = None, input_: bool = False
) -> int:
    ws.cell(row=row, column=1, value=label)
    cell = ws.cell(row=row, column=2, value=value)
    if fmt and value is not None and not isinstance(value, str):
        cell.number_format = fmt
    if input_:
        cell.font = INPUT_FONT
    return row + 1


def _plan(v: bool | None) -> str | None:
    return {True: "Да", False: "Нет"}.get(v)


def _sheet_cell_text(text: str | None, limit: int = 32000) -> str | None:
    if text is None:
        return None
    return (
        text if len(text) <= limit else text[:limit] + "… (обрезано, полный текст — в приложении)"
    )


# Журнал сделок

# Исходные 42 столбца листа «Журнал сделок» + дополнительные поля приложения.
JOURNAL_BASE = [
    "№",
    "Дата",
    "День недели",
    "Инструмент",
    "Направление",
    "Сетап",
    "Валюта\nсделки",
    "Курс USD/RUB\n(для USD)",
    "Курс\nрасчёта",
    "Депозит до\nсделки, ₽",
    "Риск, %\nот депозита",
    "Риск в\nденьгах, ₽",
    "Риск в валюте\nсделки",
    "Цена\nвхода",
    "Цена\nвыхода",
    "Стоп-\nлосс",
    "Объём\nпозиции",
    "Результат P&L\n(в валюте сделки)",
    "Комиссия\n(в валюте сделки)",
    "Чистый P&L\n(в валюте сделки)",
    "Чистый\nP&L, ₽",
    "R-мульти-\nпликатор",
    "Доходность\nсделки, %",
    "Депозит после\nсделки, ₽",
    "Итог",
    "Соблюдение\nплана",
    "Комментарий",
    "Скрин графика\n(картинка в ячейке)",
    "Ссылка на скрин\n(TradingView / файл)",
    "Скрины\nвход/выход",
    "Пик\nбаланса, ₽",
    "Просадка\nот пика, %",
    "Серия\nпобед",
    "Серия\nпоражений",
    "P&L дня\n(накоп.), ₽",
    "Результат\nдня, %",
    "P&L недели\n(накоп.), ₽",
    "Результат\nнедели, %",
    "P&L квартала\n(накоп.), ₽",
    "Результат\nквартала, %",
    "Лимиты после\nсделки",
    "Сделка при\nпревышенном\nлимите?",
]
JOURNAL_EXTRA = [
    "Время входа",
    "Дата и время выхода",
    "Длительность,\nмин",
    "Счёт",
    "Биржа",
    "Описание\nинструмента",
    "Тип\nинструмента",
    "Плечо",
    "Оценка",
    "Риск по\nоценке",
    "Статус",
    "Результат в R",
    "Упущенный R\n(пропущенные)",
    "Таймфрейм входа",
    "Стиль",
    "Модели входа",
    "Теги",
    "Источник\nкурса",
    "Копия\nсделки №",
    "Копии на счетах",
    "Связанные заметки",
    "Разбор сделки",
    "Скриншоты (ссылки)",
    "ID",
]


def journal_items(ctx: Ctx) -> list[tuple[calc.TradeIn, calc.Row | None]]:
    """Закрытые сделки по хронологии, затем открытые и пропущенные."""
    return [(r.trade, r) for r in ctx.rows] + [(t, None) for t in ctx.others]


def journal_values(
    ctx: Ctx, trade: calc.TradeIn, row: calc.Row | None, excel_row: int | None
) -> list:
    m = ctx.ledger.trades[trade.id]
    inst = m.instrument
    shots = [x for x in m.media if x.file_path]
    links = [x.source_url or media_url(x.file_path) for x in m.media if x.source_url or x.file_path]
    # Внешняя ссылка без превью (картинки лежат на листе «Скрины», их ссылки - в «Скриншоты (ссылки)»)
    first_link = next((x.source_url for x in m.media if x.link_only and x.source_url), None)
    r_input = m.result_r
    if row is not None:
        pnl_ccy = row.net_pnl + (m.commission or 0) if r_input is None else row.net_pnl
        commission = (m.commission or 0) if r_input is None else 0
    else:
        pnl_ccy, commission = (m.pnl, m.commission or 0)
    acc_s = settings_svc.calc_settings(m.account)
    base = [
        row.seq if row else None,
        trade.entry_at.date(),
        calc.WEEKDAYS_RU[trade.entry_at.weekday()],
        inst.symbol if inst else None,
        DIRECTION_RU.get(trade.direction, trade.direction),
        trade.setup,
        trade.currency,
        m.usd_rub,
        trade.fx_rate,
        row.deposit_before if row else None,
        trade.risk_pct,
        row.risk_base if row else None,
        row.risk_ccy if row else None,
        m.entry_price,
        m.exit_price,
        m.stop_loss,
        m.volume,
        pnl_ccy,
        commission,
        row.net_pnl if row else None,
        row.net_base if row else None,
        row.r if row else None,
        row.ret if row else None,
        row.deposit_after if row else None,
        calc.OUTCOME_RU[row.outcome] if row else TRADE_STATUS_RU[trade.status],
        _plan(trade.plan_followed),
        m.comment,
        f"📷 {len(shots)} шт." if shots else None,
        first_link,
        "📷 Открыть" if excel_row and (shots or links) else None,
        row.peak if row else None,
        row.drawdown if row else None,
        row.win_streak if row else None,
        row.loss_streak if row else None,
        row.day_pnl if row else None,
        row.day_ret if row else None,
        row.week_pnl if row else None,
        row.week_ret if row else None,
        row.quarter_pnl if row else None,
        row.quarter_ret if row else None,
        (
            "✅ OK"
            if not row.limits_after
            else "⛔ СТОП: " + " ".join(calc.PERIOD_RU[k] for k in row.limits_after)
        )
        if row
        else None,
        ("⛔ Да" if row.violation else "Нет") if row else None,
    ]
    extra = [
        trade.entry_at.strftime("%H:%M"),
        trade.exit_at,
        round(trade.duration_min) if trade.duration_min is not None else None,
        m.account.name,
        inst.exchange if inst else None,
        inst.description if inst else None,
        inst.type if inst else None,
        m.leverage,
        trade.grade,
        acc_s.grade_risk.get(trade.grade) if trade.grade else None,
        TRADE_STATUS_RU[trade.status],
        r_input,
        calc.potential_r(trade, ctx.ledger.rows, ctx.ledger.settings)
        if trade.status == "missed"
        else None,
        trade.timeframe,
        trade.style,
        ", ".join(trade.executions) or None,
        ", ".join(trade.tags) or None,
        FX_SOURCE_RU.get(m.fx_source, m.fx_source),
        m.parent_id,
        ", ".join(f"№{c.id} ({c.account.name})" for c in m.copies) or None,
        "; ".join(n.title for n in m.notes) or None,
        _sheet_cell_text(m.review_text),
        "\n".join(links) or None,
        m.id,
    ]
    return base + extra


def journal_formats(ctx: Ctx) -> list[str | None]:
    money_format = ctx.money
    return [
        "0",
        DATE,
        None,
        None,
        None,
        None,
        None,
        "0.0000",
        "0.0000",
        money_format,
        PCT1,
        money_format,
        "#,##0.00",
        NUM,
        NUM,
        NUM,
        NUM,
        "#,##0.00;\\-#,##0.00",
        "#,##0.00",
        "#,##0.00;\\-#,##0.00",
        money_format,
        R_FMT,
        PCT,
        money_format,
        None,
        None,
        None,
        None,
        None,
        None,
        money_format,
        PCT,
        "0",
        "0",
        money_format,
        PCT,
        money_format,
        PCT,
        money_format,
        PCT,
        None,
        None,
        None,
        DATETIME,
        "0",
        None,
        None,
        None,
        None,
        '0.##"×"',
        None,
        PCT1,
        None,
        "0.00",
        R_FMT,
        None,
        None,
        None,
        None,
        None,
        "0",
        None,
        None,
        None,
        None,
        "0",
    ]


JOURNAL_WIDTHS = [
    6,
    11,
    13,
    12,
    11,
    24,
    9,
    12,
    10,
    15,
    9,
    13,
    12,
    11,
    11,
    11,
    10,
    14,
    12,
    14,
    14,
    10,
    11,
    15,
    10,
    11,
    40,
    13,
    30,
    12,
    15,
    11,
    8,
    10,
    13,
    10,
    13,
    10,
    13,
    10,
    18,
    13,
    9,
    16,
    10,
    16,
    10,
    22,
    10,
    7,
    8,
    9,
    11,
    10,
    12,
    12,
    12,
    18,
    18,
    12,
    10,
    18,
    26,
    50,
    40,
    7,
]


# Скрины: картинки входа/выхода в ячейках


def _image(path) -> XLImage | None:
    try:
        with PILImage.open(path) as image:
            image = image.convert("RGB")
            image.thumbnail((IMG_MAX_SIDE, IMG_MAX_SIDE))
            buf = io.BytesIO()
            image.save(buf, "JPEG", quality=85, optimize=True)
            w, h = image.size
    except Exception:
        return None
    buf.seek(0)
    xl = XLImage(buf)
    k = min(IMG_BOX[0] / w, IMG_BOX[1] / h, 1.0)
    xl.width, xl.height = int(w * k), int(h * k)
    return xl


# Дашборд


def summary_with_extras(ctx: Ctx) -> dict:
    from ..api.stats import _limit_counts

    metrics = calc.summary(ctx.rows, ctx.ledger.settings, ctx.ledger.rows)
    metrics.update(calc.others_summary(ctx.others, ctx.ledger.rows, ctx.ledger.settings))
    if ctx.ledger.account_ledgers:
        metrics.update(_limit_counts(ctx.ledger, {r.id for r in ctx.rows}))
    return metrics


def account_label(ctx: Ctx) -> str:
    if ctx.ledger.account and not ctx.ledger.is_combined:
        return ctx.ledger.account.name
    return "Все счета: " + ", ".join(a.name for a in ctx.ledger.accounts)


def limit_ledgers(ctx: Ctx) -> list[trades_svc.Ledger]:
    return list(ctx.ledger.account_ledgers.values()) or [ctx.ledger]


# Лимиты


# Цели


# Листы периодов

PERIOD_HEADERS = {
    "day": [
        "Дата",
        "День недели",
        "Кол-во\nсделок",
        "Прибыль-\nных",
        "Убыточ-\nных",
        "Win rate,\n%",
        "Баланс на\nначало дня, ₽",
        "Баланс на\nконец дня, ₽",
        "P&L за\nдень, ₽",
        "Доходность\nза день, %",
        "Средний R",
        "Лучшая\nсделка, ₽",
        "Худшая\nсделка, ₽",
        "Просадка\n(мин.), %",
        "Соблюдение\nплана, %",
        "Лимит убытка\nза день, %",
        "Статус лимита\nдня",
    ],
    "week": [
        "№\nнедели",
        "Неделя",
        "Начало\nнедели",
        "Конец\nнедели",
        "Кол-во\nсделок",
        "Прибыль-\nных",
        "Убыточ-\nных",
        "Win rate,\n%",
        "Баланс на начало\nнедели, ₽",
        "P&L за\nнеделю, ₽",
        "Баланс на конец\nнедели, ₽",
        "Доходность\nза неделю, %",
        "Средний R",
        "Лучшая\nсделка, ₽",
        "Худшая\nсделка, ₽",
        "Профит-\nфактор",
        "Макс. просадка\nза неделю, %",
        "Целевая доход-\nность за неделю, %",
        "Целевой баланс\nна конец недели, ₽",
        "Выполнение\nцели, %",
        "Статус",
        "Лимит убытка\nза неделю, %",
        "Статус лимита\nнедели",
    ],
}
_COMMON_TAIL = [
    "Кол-во\nсделок",
    "Прибыль-\nных",
    "Убыточ-\nных",
    "Win rate,\n%",
    "Баланс на начало\n{g}, ₽",
    "Баланс на конец\n{g}, ₽",
    "P&L за\n{a}, ₽",
    "Доходность\nза {a}, %",
    "Средний R",
    "Лучшая\nсделка, ₽",
    "Худшая\nсделка, ₽",
    "Профит-\nфактор",
    "Макс. просадка\nза {a}, %",
    "Соблюдение\nплана, %",
]
for _k, _n, _g, _a in (
    ("month", "Месяц", "месяца", "месяц"),
    ("quarter", "Квартал", "квартала", "квартал"),
    ("year", "Год", "года", "год"),
):
    PERIOD_HEADERS[_k] = [_n, f"Начало\n{_g}", f"Конец\n{_g}"] + [
        x.format(g=_g, a=_a) for x in _COMMON_TAIL
    ]
PERIOD_HEADERS["quarter"] += [
    "Лимит убытка\nза квартал, %",
    "Лимит\nубытка, ₽",
    "Статус лимита\nквартала",
]
PERIOD_HEADERS["year"] += [
    "Целевая доход-\nность за год, %",
    "Целевой баланс\nна конец года, ₽",
    "Выполнение\nцели, %",
    "Статус",
]
PERIOD_EXTRA = [
    "Сумма R",
    "Среднее время\nв позиции, мин",
    "Движения\nсредств, ₽",
    "Сделок-\nнарушений",
]
PERIOD_SHEETS = [
    ("day", "День"),
    ("week", "Неделя"),
    ("month", "Месяц"),
    ("quarter", "Квартал"),
    ("year", "Год"),
]


def _period_values(kind: str, p: dict, hide_limits: bool) -> list:
    lim = (lambda v: None) if hide_limits else (lambda v: v)
    status = None if hide_limits or not p.get("limit_status") else LIMIT_RU[p["limit_status"]]
    if kind == "quarter" and not hide_limits and not p["trades"]:
        status = "—"
    common = [
        p["trades"],
        p["wins"],
        p["losses"],
        p["win_rate"],
        p["start_balance"],
        p["end_balance"],
        p["pnl"],
        p["return"],
        p["avg_r"],
        p["best_trade"],
        p["worst_trade"],
        p["profit_factor"],
        p["max_drawdown"],
        p["plan_followed_pct"],
    ]
    if kind == "day":
        vals = [
            p["start"],
            p["weekday"],
            p["trades"],
            p["wins"],
            p["losses"],
            p["win_rate"],
            p["start_balance"],
            p["end_balance"],
            p["pnl"],
            p["return"],
            p["avg_r"],
            p["best_trade"],
            p["worst_trade"],
            p["max_drawdown"],
            p["plan_followed_pct"],
            lim(p.get("limit")),
            status,
        ]
    elif kind == "week":
        vals = [
            p.get("week_no"),
            p["label"],
            p["start"],
            p["end"],
            p["trades"],
            p["wins"],
            p["losses"],
            p["win_rate"],
            p["start_balance"],
            p["pnl"],
            p["end_balance"],
            p["return"],
            p["avg_r"],
            p["best_trade"],
            p["worst_trade"],
            p["profit_factor"],
            p["max_drawdown"],
            p.get("goal_return"),
            p.get("goal_balance"),
            p.get("goal_progress"),
            GOAL_RU.get(p.get("goal_status")),
            lim(p.get("limit")),
            status,
        ]
    elif kind == "year":
        vals = (
            [p["start"].year, p["start"], p["end"]]
            + common
            + [
                p.get("goal_return"),
                p.get("goal_balance"),
                p.get("goal_progress"),
                GOAL_RU.get(p.get("goal_status")),
            ]
        )
    else:
        vals = [p["label"], p["start"], p["end"]] + common
        if kind == "quarter":
            vals += [lim(p.get("limit")), lim(p.get("limit_rub")), status]
    dur = p.get("avg_duration_min")
    return vals + [
        p["total_r"],
        round(dur) if dur else None,
        p.get("flows") or None,
        p["violations"],
    ]


def _period_formats(kind: str, money_format: str) -> list[str | None]:
    common = [
        "0",
        "0",
        "0",
        PCT1,
        money_format,
        money_format,
        money_format,
        PCT,
        "0.00",
        money_format,
        money_format,
        "0.00",
        PCT,
        PCT1,
    ]
    if kind == "day":
        f = [
            DATE,
            None,
            "0",
            "0",
            "0",
            PCT1,
            money_format,
            money_format,
            money_format,
            PCT,
            "0.00",
            money_format,
            money_format,
            PCT,
            PCT1,
            PCT1,
            None,
        ]
    elif kind == "week":
        f = [
            "0",
            None,
            DATE,
            DATE,
            "0",
            "0",
            "0",
            PCT1,
            money_format,
            money_format,
            money_format,
            PCT,
            "0.00",
            money_format,
            money_format,
            "0.00",
            PCT,
            PCT,
            money_format,
            PCT1,
            None,
            PCT1,
            None,
        ]
    elif kind == "year":
        f = ["0", DATE, DATE] + common + [PCT, money_format, PCT1, None]
    else:
        f = [None, DATE, DATE] + common + ([PCT1, money_format, None] if kind == "quarter" else [])
    return f + [R_FMT, "0", money_format, "0"]


# Разбивки и данные графиков

BREAKDOWNS = [
    ("grade", "Оценка сетапа"),
    ("setup", "Сетап"),
    ("instrument", "Инструмент"),
    ("direction", "Направление"),
    ("timeframe", "Таймфрейм входа"),
    ("style", "Стиль торговли"),
    ("execution", "Модель входа"),
    ("tag", "Тег"),
    ("weekday", "День недели"),
    ("hour", "Час входа"),
    ("currency", "Валюта сделки"),
    ("plan", "Соблюдение плана"),
    ("account", "Счёт"),
]


def _bd_key(field: str, key) -> str:
    if field == "direction":
        return DIRECTION_RU.get(key, str(key))
    if field == "weekday":
        return calc.WEEKDAYS_RU[int(key)]
    if field == "hour":
        return f"{int(key):02d}:00"
    return "Не указано" if key == "—" else str(key)


def sheet_breakdowns(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Разбивки")
    money_format = ctx.money
    setups = {s.name: s.description for s in ctx.session.scalars(select(Setup))}
    row = 1
    for field, title in BREAKDOWNS:
        if field == "account" and not ctx.multi:
            continue
        items = calc.breakdown_by(ctx.rows, field)
        if not items:
            continue
        ws.cell(row=row, column=1, value=f"ПО: {title.upper()}").font = SECTION_FONT
        titles = [
            title,
            "Сделок",
            "Прибыльных",
            "Убыточных",
            "Win rate",
            "Средний R",
            "Сумма R",
            f"P&L, {ctx.sign}",
            f"Средний P&L, {ctx.sign}",
            "Профит-фактор",
            "Соблюдение плана",
            "Среднее время, мин",
        ]
        if field == "setup":
            titles.append("Описание сетапа")
        data = []
        for g in items:
            vals = [
                _bd_key(field, g["key"]),
                g["trades"],
                g["wins"],
                g["losses"],
                g["win_rate"],
                g["avg_r"],
                g["total_r"],
                g["pnl"],
                g["avg_pnl"],
                g["profit_factor"],
                g["plan_followed_pct"],
                round(g["avg_duration_min"]) if g.get("avg_duration_min") else None,
            ]
            if field == "setup":
                vals.append(setups.get(g["key"]))
            data.append(vals)
        last = write_table(
            ws,
            titles,
            data,
            [
                None,
                "0",
                "0",
                "0",
                PCT1,
                R_FMT,
                R_FMT,
                money_format,
                money_format,
                "0.00",
                PCT1,
                "0",
                None,
            ],
            start_row=row + 1,
            filter_=False,
        )
        pnl_colors(ws, f"H{row + 2}:H{last}")
        row = last + 3
    ws.column_dimensions["A"].width = 30
    for col in "BCDEFGHIJKL":
        ws.column_dimensions[col].width = 13
    ws.column_dimensions["M"].width = 40


def sheet_charts_data(wb: Workbook, ctx: Ctx) -> None:
    """Ряды графиков приложения: распределение R, кумулятивный R, скользящие метрики, серии, день × час."""
    if not ctx.rows:
        return
    ws = wb.create_sheet("Графики")
    chart = calc.chart_series(ctx.rows, ctx.ledger.settings, ctx.ledger.rows, ctx.window)
    money_format = ctx.money
    # 1. По сделкам: кумулятивный R и скользящие метрики
    data = [
        [
            e["seq"],
            e["at"],
            e["balance"],
            e["peak"],
            e["drawdown"],
            e["cum_r"],
            ro["win_rate"] if ro["full"] else None,
            ro["avg_r"] if ro["full"] else None,
        ]
        for e, ro in zip(chart["equity"], chart["rolling"])
    ]
    last = write_table(
        ws,
        [
            "№",
            "Дата входа",
            f"Баланс, {ctx.sign}",
            f"Пик, {ctx.sign}",
            "Просадка от пика",
            "Накопленный R",
            f"Win rate (скольз. {ctx.window})",
            f"Средний R (скольз. {ctx.window})",
        ],
        data,
        ["0", DATETIME, money_format, money_format, PCT, R_FMT, PCT1, R_FMT],
        widths=[7, 16, 15, 15, 12, 13, 15, 15],
    )
    c1 = LineChart()
    c1.title = "Кумулятивный R"
    c1.height, c1.width = 7, 16
    c1.add_data(Reference(ws, min_col=6, min_row=1, max_row=last), titles_from_data=True)
    c1.legend = None
    ws.add_chart(c1, "T2")
    c2 = LineChart()
    c2.title = "Просадка от пика (underwater)"
    c2.height, c2.width = 7, 16
    c2.add_data(Reference(ws, min_col=5, min_row=1, max_row=last), titles_from_data=True)
    c2.legend = None
    ws.add_chart(c2, "T17")
    # 2. Распределение R
    col = 10
    ws.cell(row=1, column=col, value="Распределение R").font = SECTION_FONT
    header_row_at(ws, 2, col, ["R от", "R до", "Сделок"])
    for i, b in enumerate(chart["r_hist"], start=3):
        ws.cell(row=i, column=col, value=b["from"])
        ws.cell(row=i, column=col + 1, value=b["to"])
        ws.cell(row=i, column=col + 2, value=b["count"])
    if chart["r_hist"]:
        bc = BarChart()
        bc.title = "Распределение R"
        bc.height, bc.width = 7, 16
        end = 2 + len(chart["r_hist"])
        bc.add_data(Reference(ws, min_col=col + 2, min_row=2, max_row=end), titles_from_data=True)
        bc.set_categories(Reference(ws, min_col=col, min_row=3, max_row=end))
        bc.legend = None
        ws.add_chart(bc, "T32")
    # 3. Серии
    col = 14
    ws.cell(row=1, column=col, value="Серии побед и поражений").font = SECTION_FONT
    header_row_at(ws, 2, col, ["Тип", "Длина", "Сделки №", f"P&L, {ctx.sign}"])
    for i, streak in enumerate(chart["streaks"], start=3):
        ws.cell(
            row=i,
            column=col,
            value={"win": "Победы", "loss": "Поражения", "be": "БУ"}[streak["type"]],
        )
        ws.cell(row=i, column=col + 1, value=streak["length"])
        ws.cell(row=i, column=col + 2, value=f"{streak['start_seq']}–{streak['end_seq']}")
        ws.cell(row=i, column=col + 3, value=streak["pnl"]).number_format = money_format
    # 4. День недели × час
    hm_row = max(last, 3 + len(chart["streaks"]), 3 + len(chart["r_hist"])) + 3
    ws.cell(
        row=hm_row, column=1, value=f"День недели × час входа: сделок / P&L, {ctx.sign} / средний R"
    ).font = SECTION_FONT
    hours = sorted({c["hour"] for c in chart["heatmap"]})
    header_row_at(ws, hm_row + 1, 1, ["День"] + [f"{h:02d}:00" for h in hours])
    cells = {(c["weekday"], c["hour"]): c for c in chart["heatmap"]}
    for weekday in range(7):
        row = hm_row + 2 + weekday
        ws.cell(row=row, column=1, value=calc.WEEKDAYS_RU[weekday])
        for j, h in enumerate(hours, start=2):
            c = cells.get((weekday, h))
            if c:
                ws.cell(
                    row=row,
                    column=j,
                    value=f"{c['trades']} / {c['pnl']:,.0f} / {c['avg_r']:+.2f}R".replace(",", " "),
                )
    for coln in range(10, 18):
        ws.column_dimensions[get_column_letter(coln)].width = 12


def header_row_at(ws: Worksheet, row: int, col: int, titles: list[str]) -> None:
    for j, title in enumerate(titles):
        cell = ws.cell(row=row, column=col + j, value=title)
        cell.fill, cell.font, cell.alignment = HEAD_FILL, HEAD_FONT, WRAP


# Счета, движения средств, заметки, справочники, курсы


def sheet_accounts(wb: Workbook, ctx: Ctx) -> None:
    from ..api.accounts import portfolio

    ws = wb.create_sheet("Счета")
    portfolio_data = portfolio(ctx.session)
    titles = [
        "Счёт",
        "Валюта",
        "Брокер / проп",
        "Статус",
        "Описание",
        "Архив",
        "Начальный\nдепозит",
        "Баланс",
        "P&L",
        "Доходность",
        "Win rate",
        "Макс.\nпросадка",
        "Сделок",
        "Открытых",
        "Пополнения",
        "Выводы",
        "Выплаты",
        "Баланс в RUB",
        "Баланс в USD",
        "Баланс в USDT",
        "Лимит\nдня",
        "Лимит\nнедели",
        "Лимит\nквартала",
        "Близко к\nлимиту от",
        "Риск A+",
        "Риск A",
        "Риск B+",
        "Риск B",
        "Цель\nв неделю",
        "Цель\nв год",
    ]
    data, fmts_rows = [], []
    for account in portfolio_data["accounts"]:
        grade_risk = account["grade_risk"] or {}
        data.append(
            [
                account["name"],
                account["base_currency"],
                account["broker"],
                settings_svc.ACCOUNT_STATUSES.get(account["status"], account["status"]),
                account["description"],
                "Да" if account["archived"] else "Нет",
                account["initial_deposit"],
                account["balance"],
                account["pnl"],
                account["return"],
                account["win_rate"],
                account["max_drawdown"],
                account["trades"],
                account["open_trades"],
                account["deposits"],
                account["withdrawals"],
                account["payouts"],
                account["balance_in"]["RUB"],
                account["balance_in"]["USD"],
                account["balance_in"]["USDT"],
                account["limit_day"],
                account["limit_week"],
                account["limit_quarter"],
                account["near_ratio"],
                grade_risk.get("A+"),
                grade_risk.get("A"),
                grade_risk.get("B+"),
                grade_risk.get("B"),
                account["goal_week"],
                account["goal_year"],
            ]
        )
        fmts_rows.append(money_fmt(account["base_currency"]))
    fmts = (
        [None] * 6
        + ["#,##0.00"] * 3
        + [PCT, PCT1, PCT, "0", "0"]
        + ["#,##0.00"] * 3
        + [money_fmt("RUB"), money_fmt("USD"), money_fmt("USDT")]
        + [PCT1] * 4
        + [PCT] * 4
        + [PCT] * 2
    )
    last = write_table(ws, titles, data, fmts)
    for i, f in enumerate(fmts_rows, start=2):
        for col in ("G", "H", "I", "O", "P", "Q"):
            ws[f"{col}{i}"].number_format = f
    row = last + 2
    ws.cell(
        row=row,
        column=1,
        value=f"Курс USD/RUB на {portfolio_data['date']:%d.%m.%Y}: {portfolio_data['usd_rub']:.4f} "
        f"({'ЦБ РФ' if portfolio_data['rate_source'] == 'cbr' else 'по умолчанию'}); USDT = USD",
    )
    row += 1
    for k, label in (("RUB", "₽"), ("USD", "$"), ("USDT", "USDT")):
        ws.cell(row=row, column=1, value=f"Портфель в {k}")
        cell = ws.cell(row=row, column=2, value=portfolio_data["totals"][k])
        cell.number_format = money_fmt(k)
        ws.cell(row=row, column=3, value=f"P&L в {k}")
        cell = ws.cell(row=row, column=4, value=portfolio_data["totals_pnl"][k])
        cell.number_format = money_fmt(k)
        row += 1
    ws.column_dimensions["A"].width = 26


def sheet_cash_flows(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Движения средств")
    data = []
    for account in ctx.ledger.accounts:
        for flow in account.cash_flows:
            data.append(
                [
                    account.name,
                    flow.at,
                    FLOW_RU.get(flow.kind, flow.kind),
                    flow.amount,
                    account.base_currency,
                    flow.comment,
                    flow.id,
                ]
            )
    data.sort(key=lambda x: x[1])
    write_table(
        ws,
        ["Счёт", "Дата", "Тип", "Сумма", "Валюта", "Комментарий", "ID"],
        data,
        [None, DATETIME, None, "#,##0.00;\\-#,##0.00", None, None, "0"],
        widths=[24, 16, 14, 14, 9, 40, 7],
    )
    if data:
        pnl_colors(ws, f"D2:D{len(data) + 1}")


def sheet_notes(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Заметки")
    notes = ctx.session.scalars(select(Note).order_by(Note.period_start, Note.created_at)).all()
    data = []
    for n in notes:
        imgs = sorted(set(re.findall(r'src="(/media/[^"]+)"', n.content_html or "")))
        last_used = max((t.entry_at for t in n.trades), default=None)
        data.append(
            [
                settings_svc.NOTE_TYPES.get(n.type, n.type),
                n.title,
                n.period_start,
                n.period_end,
                settings_svc.NOTE_BIAS.get(n.bias) if n.bias else None,
                n.instrument.symbol if n.instrument else None,
                ", ".join(t.name for t in n.tags) or None,
                ", ".join(
                    f"ID {t.id} {t.instrument.symbol if t.instrument else ''} {t.entry_at:%d.%m.%Y}"
                    for t in n.trades
                )
                or None,
                len(n.trades),
                last_used,
                "Да" if n.archived else "Нет",
                n.created_at,
                n.updated_at,
                _sheet_cell_text(n.content_text),
                "\n".join(f"http://{config.HOST}:{config.PORT}{x}" for x in imgs) or None,
                n.id,
            ]
        )
    last = write_table(
        ws,
        [
            "Тип",
            "Заголовок",
            "Период с",
            "Период по",
            "Настрой",
            "Инструмент",
            "Теги",
            "Связанные сделки",
            "Популяр-\nность",
            "Последнее\nиспользование",
            "Архив",
            "Создано",
            "Изменено",
            "Текст",
            "Картинки",
            "ID",
        ],
        data,
        [
            None,
            None,
            DATE,
            DATE,
            None,
            None,
            None,
            None,
            "0",
            DATETIME,
            None,
            DATETIME,
            DATETIME,
            None,
            None,
            "0",
        ],
        widths=[20, 30, 11, 11, 12, 12, 16, 30, 9, 15, 7, 15, 15, 90, 40, 6],
    )
    for i in range(2, last + 1):
        ws[f"N{i}"].alignment = TOP
        ws[f"H{i}"].alignment = TOP
        ws.row_dimensions[i].height = 120


def sheet_dictionaries(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Справочники")
    session = ctx.session
    col = 1

    def block(title: str, headers: list[str], data: list[list], widths: list[int]) -> None:
        nonlocal col
        ws.cell(row=1, column=col, value=title).font = SECTION_FONT
        header_row_at(ws, 2, col, headers)
        for i, values in enumerate(data, start=3):
            for j, v in enumerate(values):
                ws.cell(row=i, column=col + j, value=v).alignment = TOP
        for j, w in enumerate(widths):
            ws.column_dimensions[get_column_letter(col + j)].width = w
        col += len(headers) + 1

    block(
        "Сетапы",
        ["Сетап", "Описание"],
        [[x.name, x.description] for x in session.scalars(select(Setup).order_by(Setup.name))],
        [26, 40],
    )
    block(
        "Теги",
        ["Тег", "Цвет"],
        [[x.name, x.color] for x in session.scalars(select(Tag).order_by(Tag.name))],
        [18, 9],
    )
    block(
        "Инструменты",
        ["Тикер", "Биржа", "Описание", "Тип", "Валюта", "Избранное"],
        [
            [x.symbol, x.exchange, x.description, x.type, x.currency, "★" if x.favorite else None]
            for x in session.scalars(select(Instrument).order_by(Instrument.symbol))
        ],
        [12, 10, 28, 9, 8, 9],
    )
    for kind, title in settings_svc.ATTR_KINDS.items():
        block(
            title,
            [title],
            [
                [x.name]
                for x in session.scalars(
                    select(TradeAttr).where(TradeAttr.kind == kind).order_by(TradeAttr.position)
                )
            ],
            [18],
        )
    tpl = settings_svc.get_templates(session)
    custom = {t.type for t in session.scalars(select(NoteTemplate))}
    from ..api.notes import html_to_text

    names = {**settings_svc.NOTE_TYPES, **settings_svc.TEMPLATE_TYPES}
    block(
        "Шаблоны",
        ["Шаблон", "Изменён", "Разделы"],
        [
            [names.get(k, k), "Да" if k in custom else "Нет", html_to_text(v)]
            for k, v in tpl.items()
        ],
        [24, 9, 60],
    )


def sheet_fx(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Курсы ЦБ")
    rates = ctx.session.scalars(select(FxRate).order_by(FxRate.date)).all()
    write_table(
        ws,
        ["Дата", "Курс USD/RUB", "Дата установки ЦБ"],
        [[r.date, r.rate, r.cbr_date] for r in rates],
        [DATE, "0.0000", DATE],
        widths=[12, 14, 18],
    )


# Сборка


# CSV: тот же состав столбцов, что и «Журнал сделок»


def _ru(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Да" if v else "Нет"
    if isinstance(v, float):
        return f"{v:.10g}".replace(".", ",")
    if isinstance(v, int):
        return str(v)
    if isinstance(v, datetime):
        return v.strftime("%d.%m.%Y %H:%M")
    if isinstance(v, date):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, time):
        return v.strftime("%H:%M")
    return str(v)


def build_csv(ctx: Ctx) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    titles = [ctx.h(x).replace("\n", " ").replace("- ", "") for x in JOURNAL_BASE + JOURNAL_EXTRA]
    w.writerow(titles)
    for trade, row in journal_items(ctx):
        w.writerow([_ru(v) for v in journal_values(ctx, trade, row, None)])
    return buf.getvalue().encode("utf-8-sig")


def filters_text(filters: trades_svc.Filters) -> str:
    parts = []
    if filters.date_from or filters.date_to:
        parts.append(f"даты {filters.date_from or '…'} – {filters.date_to or '…'}")
    for label, vals in (
        ("инструменты", filters.instruments),
        ("сетапы", filters.setups),
        ("оценки", filters.grades),
        ("валюты", filters.currencies),
        ("направления", filters.directions),
        ("теги", filters.tags),
        ("ТФ", filters.timeframes),
        ("стили", filters.styles),
        ("модели", filters.executions),
    ):
        if vals:
            parts.append(f"{label}: {', '.join(vals)}")
    if filters.outcome:
        parts.append(f"итог: {filters.outcome}")
    if filters.plan:
        parts.append(f"план: {filters.plan}")
    if filters.copies:
        parts.append("без копий")
    if filters.last:
        parts.append(f"последние {filters.last}")
    return "; ".join(parts)
