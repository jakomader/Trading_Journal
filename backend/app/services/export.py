"""Полная выгрузка журнала в .xlsx и .csv.

Книга повторяет структуру исходного Excel-журнала (Дашборд, Лимиты, Цели, Журнал сделок, Скрины,
День/Неделя/Месяц/Квартал/Год — те же заголовки) и дополняет её всем, что есть в приложении:
новые поля сделок, картинки скриншотов, разбивки, данные графиков, счета, движения средств,
заметки, справочники, курсы ЦБ. Выгрузку можно импортировать обратно без потерь.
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
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet
from PIL import Image as PILImage
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, config
from ..models import FxRate, Instrument, Note, NoteTemplate, Setup, Tag, TradeAttr
from . import fx, settings as settings_svc, trades as trades_svc

# --- Оформление (как в исходной книге) -----------------------------------------------------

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
LIMIT_RU = {calc.STATUS_OK: "✅ В норме", calc.STATUS_NEAR: "⚠ Близко к лимиту", calc.STATUS_STOP: "⛔ Превышен — стоп"}
GOAL_RU = {calc.GOAL_ABOVE: "✓ Выше цели", calc.GOAL_NEAR: "≈ Около цели", calc.GOAL_BELOW: "↓ Ниже цели"}
FX_SOURCE_RU = {"fixed": "без пересчёта", "manual": "вручную", "cbr": "ЦБ РФ", "default": "по умолчанию"}
KIND_RU = {"entry": "Вход", "exit": "Выход", "htf": "Старший ТФ", "other": "Другое", "note": "Заметка"}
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


# --- Помощники записи ------------------------------------------------------------------------


def header_row(ws: Worksheet, titles: list[str], row: int = 1, height: float = 45) -> None:
    for j, title in enumerate(titles, start=1):
        c = ws.cell(row=row, column=j, value=title)
        c.fill, c.font, c.alignment = HEAD_FILL, HEAD_FONT, WRAP
    ws.row_dimensions[row].height = height


def write_table(ws: Worksheet, titles: list[str], data: list[list], fmts: list[str | None] | None = None,
                start_row: int = 1, widths: list[float] | None = None, filter_: bool = True) -> int:
    """Таблица с шапкой; возвращает номер последней строки."""
    header_row(ws, titles, start_row, 45 if any("\n" in t for t in titles) else 30)
    for i, values in enumerate(data, start=start_row + 1):
        for j, v in enumerate(values, start=1):
            c = ws.cell(row=i, column=j, value=v)
            if fmts and j <= len(fmts) and fmts[j - 1] and v is not None and not isinstance(v, str):
                c.number_format = fmts[j - 1]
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
    ws.conditional_formatting.add(rng, CellIsRule(operator="greaterThan", formula=["0"], font=Font(color="0B7D0B")))
    ws.conditional_formatting.add(rng, CellIsRule(operator="lessThan", formula=["0"], font=Font(color="C52F2F")))


def status_colors(ws: Worksheet, rng: str) -> None:
    first = rng.split(":")[0]
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'ISNUMBER(SEARCH("⛔",{first}))'], fill=NEG_FILL))
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'ISNUMBER(SEARCH("⚠",{first}))'], fill=WARN_FILL))
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'ISNUMBER(SEARCH("✅",{first}))'], fill=POS_FILL))


def section(ws: Worksheet, row: int, title: str) -> int:
    ws.cell(row=row, column=1, value=title).font = SECTION_FONT
    return row + 1


def kv(ws: Worksheet, row: int, label: str, value, fmt: str | None = None, input_: bool = False) -> int:
    ws.cell(row=row, column=1, value=label)
    c = ws.cell(row=row, column=2, value=value)
    if fmt and value is not None and not isinstance(value, str):
        c.number_format = fmt
    if input_:
        c.font = INPUT_FONT
    return row + 1


def _plan(v: bool | None) -> str | None:
    return {True: "Да", False: "Нет"}.get(v)


def _sheet_cell_text(text: str | None, limit: int = 32000) -> str | None:
    if text is None:
        return None
    return text if len(text) <= limit else text[:limit] + "… (обрезано, полный текст — в приложении)"


# --- Журнал сделок ------------------------------------------------------------------------------

# Исходные 42 столбца листа «Журнал сделок» + дополнительные поля приложения.
JOURNAL_BASE = [
    "№", "Дата", "День недели", "Инструмент", "Направление", "Сетап", "Валюта\nсделки", "Курс USD/RUB\n(для USD)",
    "Курс\nрасчёта", "Депозит до\nсделки, ₽", "Риск, %\nот депозита", "Риск в\nденьгах, ₽", "Риск в валюте\nсделки",
    "Цена\nвхода", "Цена\nвыхода", "Стоп-\nлосс", "Объём\nпозиции", "Результат P&L\n(в валюте сделки)",
    "Комиссия\n(в валюте сделки)", "Чистый P&L\n(в валюте сделки)", "Чистый\nP&L, ₽", "R-мульти-\nпликатор",
    "Доходность\nсделки, %", "Депозит после\nсделки, ₽", "Итог", "Соблюдение\nплана", "Комментарий",
    "Скрин графика\n(картинка в ячейке)", "Ссылка на скрин\n(TradingView / файл)", "Скрины\nвход/выход",
    "Пик\nбаланса, ₽", "Просадка\nот пика, %", "Серия\nпобед", "Серия\nпоражений", "P&L дня\n(накоп.), ₽",
    "Результат\nдня, %", "P&L недели\n(накоп.), ₽", "Результат\nнедели, %", "P&L квартала\n(накоп.), ₽",
    "Результат\nквартала, %", "Лимиты после\nсделки", "Сделка при\nпревышенном\nлимите?",
]
JOURNAL_EXTRA = [
    "Время входа", "Дата и время выхода", "Длительность,\nмин", "Счёт", "Биржа", "Описание\nинструмента",
    "Тип\nинструмента", "Оценка", "Риск по\nоценке", "Статус", "Результат в R", "Упущенный R\n(пропущенные)",
    "Таймфрейм входа", "Стиль", "Модели входа", "Теги", "Источник\nкурса", "Копия\nсделки №", "Копии на счетах",
    "Связанные заметки", "Разбор сделки", "Скриншоты (ссылки)", "ID",
]


def journal_items(ctx: Ctx) -> list[tuple[calc.TradeIn, calc.Row | None]]:
    """Закрытые сделки по хронологии, затем открытые и пропущенные."""
    return [(r.trade, r) for r in ctx.rows] + [(t, None) for t in ctx.others]


def journal_values(ctx: Ctx, t: calc.TradeIn, r: calc.Row | None, excel_row: int | None) -> list:
    m = ctx.ledger.trades[t.id]
    inst = m.instrument
    shots = [x for x in m.media if x.file_path]
    links = [x.source_url or media_url(x.file_path) for x in m.media if x.source_url or x.file_path]
    # Внешняя ссылка без превью (картинки лежат на листе «Скрины», их ссылки — в «Скриншоты (ссылки)»)
    first_link = next((x.source_url for x in m.media if x.link_only and x.source_url), None)
    r_input = m.result_r
    if r is not None:
        pnl_ccy = r.net_pnl + (m.commission or 0) if r_input is None else r.net_pnl
        commission = (m.commission or 0) if r_input is None else 0
    else:
        pnl_ccy, commission = (m.pnl, m.commission or 0)
    acc_s = settings_svc.calc_settings(m.account)
    base = [
        r.seq if r else None,
        t.entry_at.date(),
        calc.WEEKDAYS_RU[t.entry_at.weekday()],
        inst.symbol if inst else None,
        DIRECTION_RU.get(t.direction, t.direction),
        t.setup,
        t.currency,
        m.usd_rub,
        t.fx_rate,
        r.deposit_before if r else None,
        t.risk_pct,
        r.risk_base if r else None,
        r.risk_ccy if r else None,
        m.entry_price, m.exit_price, m.stop_loss, m.volume,
        pnl_ccy, commission,
        r.net_pnl if r else None,
        r.net_base if r else None,
        r.r if r else None,
        r.ret if r else None,
        r.deposit_after if r else None,
        calc.OUTCOME_RU[r.outcome] if r else TRADE_STATUS_RU[t.status],
        _plan(t.plan_followed),
        m.comment,
        f"📷 {len(shots)} шт." if shots else None,
        first_link,
        "📷 Открыть" if excel_row and (shots or links) else None,
        r.peak if r else None,
        r.drawdown if r else None,
        r.win_streak if r else None,
        r.loss_streak if r else None,
        r.day_pnl if r else None,
        r.day_ret if r else None,
        r.week_pnl if r else None,
        r.week_ret if r else None,
        r.quarter_pnl if r else None,
        r.quarter_ret if r else None,
        ("✅ OK" if not r.limits_after else "⛔ СТОП: " + " ".join(calc.PERIOD_RU[k] for k in r.limits_after)) if r else None,
        ("⛔ Да" if r.violation else "Нет") if r else None,
    ]
    extra = [
        t.entry_at.strftime("%H:%M"),
        t.exit_at,
        round(t.duration_min) if t.duration_min is not None else None,
        m.account.name,
        inst.exchange if inst else None,
        inst.description if inst else None,
        inst.type if inst else None,
        t.grade,
        acc_s.grade_risk.get(t.grade) if t.grade else None,
        TRADE_STATUS_RU[t.status],
        r_input,
        calc.potential_r(t, ctx.ledger.rows, ctx.ledger.settings) if t.status == "missed" else None,
        t.timeframe,
        t.style,
        ", ".join(t.executions) or None,
        ", ".join(t.tags) or None,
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
    mo = ctx.money
    return [
        "0", DATE, None, None, None, None, None, "0.0000", "0.0000", mo, PCT1, mo, "#,##0.00", NUM, NUM, NUM, NUM,
        "#,##0.00;\\-#,##0.00", "#,##0.00", "#,##0.00;\\-#,##0.00", mo, R_FMT, PCT, mo, None, None, None, None, None,
        None, mo, PCT, "0", "0", mo, PCT, mo, PCT, mo, PCT, None, None,
        None, DATETIME, "0", None, None, None, None, None, PCT1, None, "0.00", R_FMT, None, None, None, None, None,
        "0", None, None, None, None, "0",
    ]


JOURNAL_WIDTHS = [6, 11, 13, 12, 11, 24, 9, 12, 10, 15, 9, 13, 12, 11, 11, 11, 10, 14, 12, 14, 14, 10, 11, 15, 10,
                  11, 40, 13, 30, 12, 15, 11, 8, 10, 13, 10, 13, 10, 13, 10, 18, 13,
                  9, 16, 10, 16, 10, 22, 10, 8, 9, 11, 10, 12, 12, 12, 18, 18, 12, 10, 18, 26, 50, 40, 7]


def sheet_journal(wb: Workbook, ctx: Ctx) -> int:
    ws = wb.create_sheet("Журнал сделок")
    items = journal_items(ctx)
    titles = [ctx.h(x) for x in JOURNAL_BASE + JOURNAL_EXTRA]
    data = [journal_values(ctx, t, r, i + 2) for i, (t, r) in enumerate(items)]
    last = write_table(ws, titles, data, journal_formats(ctx), widths=JOURNAL_WIDTHS)
    for i in range(2, last + 1):
        ws.row_dimensions[i].height = 30
        for col in ("AA", "BK"):
            ws[f"{col}{i}"].alignment = TOP
        link = ws[f"AC{i}"]
        if isinstance(link.value, str) and link.value.startswith("http"):
            link.hyperlink, link.font = link.value, LINK_FONT
        if ws[f"AD{i}"].value:
            ws[f"AD{i}"].hyperlink = f"#'Скрины'!G{i}"
            ws[f"AD{i}"].font = LINK_FONT
    if last >= 2:
        pnl_colors(ws, f"U2:U{last}")
        pnl_colors(ws, f"V2:V{last}")
        ws.conditional_formatting.add(f"Y2:Y{last}", CellIsRule(operator="equal", formula=['"Прибыль"'], fill=POS_FILL))
        ws.conditional_formatting.add(f"Y2:Y{last}", CellIsRule(operator="equal", formula=['"Убыток"'], fill=NEG_FILL))
        status_colors(ws, f"AO2:AP{last}")
    # Подсказки ввода, как в исходной книге
    for rng, values in (("E2:E2000", "Лонг,Шорт"), ("G2:G2000", "RUB,USD,USDT"), ("Z2:Z2000", "Да,Нет"),
                        ("AX2:AX2000", "A+,A,B+,B"), ("AZ2:AZ2000", "Закрыта,Открыта,Пропущена")):
        dv = DataValidation(type="list", formula1=f'"{values}"', allow_blank=True)
        dv.add(rng)
        ws.add_data_validation(dv)
    return len(ctx.rows)


# --- Скрины: картинки входа/выхода в ячейках ------------------------------------------------------


def _image(path) -> XLImage | None:
    try:
        with PILImage.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((IMG_MAX_SIDE, IMG_MAX_SIDE))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85, optimize=True)
            w, h = im.size
    except Exception:
        return None
    buf.seek(0)
    xl = XLImage(buf)
    k = min(IMG_BOX[0] / w, IMG_BOX[1] / h, 1.0)
    xl.width, xl.height = int(w * k), int(h * k)
    return xl


def sheet_screens(wb: Workbook, ctx: Ctx, with_images: bool) -> None:
    ws = wb.create_sheet("Скрины")
    titles = ["№", "Дата", "Инструмент", "Направ-\nление", "Итог", ctx.h("Чистый\nP&L, ₽"),
              "Скрин ВХОДА\n(вставьте картинку сюда)", "Скрин ВЫХОДА\n(вставьте картинку сюда)", "Заметки по графику",
              None, "Старший ТФ /\nдругие скрины"]
    header_row(ws, [x or "" for x in titles], 1, 31.5)
    widths = {"A": 6, "B": 11, "C": 12, "D": 9, "E": 10, "F": 13, "G": 70, "H": 70, "I": 34, "J": 12}
    for k, v in widths.items():
        ws.column_dimensions[k].width = v
    ws.freeze_panes = "G2"
    max_extra = 0
    for i, (t, r) in enumerate(journal_items(ctx), start=2):
        m = ctx.ledger.trades[t.id]
        ws.cell(row=i, column=1, value=r.seq if r else None)
        ws.cell(row=i, column=2, value=t.entry_at.date()).number_format = DATE
        ws.cell(row=i, column=3, value=t.instrument)
        ws.cell(row=i, column=4, value=DIRECTION_RU.get(t.direction))
        ws.cell(row=i, column=5, value=calc.OUTCOME_RU[r.outcome] if r else TRADE_STATUS_RU[t.status])
        c = ws.cell(row=i, column=6, value=r.net_base if r else None)
        c.number_format = ctx.money
        back = ws.cell(row=i, column=10, value="← в журнал")
        back.hyperlink, back.font = f"#'Журнал сделок'!A{i}", LINK_FONT
        files = [x for x in m.media if x.file_path]
        entry = next((x for x in files if x.kind == "entry"), None)
        exit_ = next((x for x in files if x.kind == "exit" and x is not entry), None)
        rest = [x for x in files if x is not entry and x is not exit_]
        notes = [f"{KIND_RU.get(x.kind, x.kind)}: {x.caption}" for x in m.media if x.caption]
        notes += [f"Ссылка: {x.source_url}" for x in m.media if x.link_only and x.source_url]
        ws.cell(row=i, column=9, value="\n".join(notes) or None).alignment = TOP
        placed = False
        for col, med in [("G", entry), ("H", exit_)] + [(get_column_letter(11 + k), x) for k, x in enumerate(rest)]:
            if med is None:
                continue
            img = _image(config.MEDIA_DIR / med.file_path) if with_images else None
            if img is not None:
                ws.add_image(img, f"{col}{i}")
                placed = True
            else:
                cell = ws[f"{col}{i}"]
                cell.value, cell.hyperlink, cell.font = media_url(med.file_path), media_url(med.file_path), LINK_FONT
        max_extra = max(max_extra, len(rest))
        ws.row_dimensions[i].height = 180 if placed else 18
    for k in range(max_extra):
        col = get_column_letter(11 + k)
        ws.column_dimensions[col].width = 70
        if k:
            c = ws.cell(row=1, column=11 + k, value="")
            c.fill = HEAD_FILL


# --- Дашборд -----------------------------------------------------------------------------------


def summary_with_extras(ctx: Ctx) -> dict:
    from ..api.stats import _limit_counts

    m = calc.summary(ctx.rows, ctx.ledger.settings, ctx.ledger.rows)
    m.update(calc.others_summary(ctx.others, ctx.ledger.rows, ctx.ledger.settings))
    if ctx.ledger.account_ledgers:
        m.update(_limit_counts(ctx.ledger, {r.id for r in ctx.rows}))
    return m


def account_label(ctx: Ctx) -> str:
    if ctx.ledger.account and not ctx.ledger.is_combined:
        return ctx.ledger.account.name
    return "Все счета: " + ", ".join(a.name for a in ctx.ledger.accounts)


def limit_ledgers(ctx: Ctx) -> list[trades_svc.Ledger]:
    return list(ctx.ledger.account_ledgers.values()) or [ctx.ledger]


def sheet_dashboard(wb: Workbook, ctx: Ctx, m: dict, n_journal: int) -> None:
    ws = wb.active
    ws.title = "Дашборд"
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 22
    mo = ctx.money
    ws["A1"] = "ТОРГОВЫЙ ЖУРНАЛ — ДАШБОРД"
    ws["A1"].font = TITLE_FONT
    ws["A2"] = (f"{account_label(ctx)} · валюта {ctx.ccy} · выгрузка {datetime.now():%d.%m.%Y %H:%M}"
                + (f" · фильтр: {ctx.filters_text}" if ctx.filters_text else ""))
    row = section(ws, 4, "ПАРАМЕТРЫ")
    if not ctx.ledger.is_combined and ctx.ledger.account:
        row = kv(ws, row, "Счёт", ctx.ledger.account.name)
    row = kv(ws, row, "Валюта счёта", ctx.ccy)
    row = kv(ws, row, f"Начальный депозит, {ctx.sign}", ctx.ledger.settings.initial_deposit, mo, True)
    default_rate = float(settings_svc.get_all(ctx.session)["default_usd_rate"])
    row = kv(ws, row, "Курс USD/RUB по умолчанию", default_rate, "0.00", True)
    cur = fx.current_usd_rate(ctx.session, default_rate)
    row = kv(ws, row, "Текущий курс USD/RUB (ЦБ)", cur.rate, "0.0000")
    row = section(ws, row + 1, "СТАТУС ТОРГОВЛИ (по листу «Лимиты»)")
    for lg in limit_ledgers(ctx):
        st = calc.limit_status(lg.rows, lg.settings, date.today())
        prefix = f"{lg.account.name}: " if ctx.multi and lg.account else ""
        c = ws.cell(row=row, column=1, value=prefix + st["message"])
        c.font = Font(bold=True, color="C52F2F" if st["status"] == "stop" else "9A6500" if st["status"] == "near" else "0B7D0B")
        row += 1

    row = section(ws, row + 1, "ОБЩИЕ ПОКАЗАТЕЛИ")
    for label, val, fmt in [
        (f"Текущий баланс, {ctx.sign}", m["current_balance"], mo),
        (f"Общая прибыль / убыток, {ctx.sign}", m["total_pnl"], mo),
        ("Общая доходность, %", m["total_return"], PCT),
        ("Всего сделок", m["trades"], "0"),
        ("Прибыльных сделок", m["wins"], "0"),
        ("Убыточных сделок", m["losses"], "0"),
        ("Сделок в безубыток", m["breakeven"], "0"),
        ("Win rate, %", m["win_rate"], PCT),
        ("Профит-фактор", m["profit_factor"], "0.00"),
    ]:
        row = kv(ws, row, label, val, fmt)
    row = section(ws, row + 1, "СДЕЛКИ: R И МАТОЖИДАНИЕ")
    for label, val, fmt in [
        ("Средний R (все сделки)", m["avg_r"], R_FMT),
        ("Средний R прибыльных", m["avg_r_win"], R_FMT),
        ("Средний R убыточных", m["avg_r_loss"], R_FMT),
        ("Сумма R", m["total_r"], R_FMT),
        (f"Матожидание на сделку, {ctx.sign}", m["expectancy"], mo),
        (f"Средняя прибыль (выигрышные), {ctx.sign}", m["avg_win"], mo),
        (f"Средний убыток (проигрышные), {ctx.sign}", m["avg_loss"], mo),
        ("Средняя прибыль, % депозита", m["avg_win_pct"], PCT),
        ("Средний убыток, % депозита", m["avg_loss_pct"], PCT),
        (f"Лучшая сделка, {ctx.sign}", m["best_trade"], mo),
        (f"Худшая сделка, {ctx.sign}", m["worst_trade"], mo),
        (f"Средний P&L в месяц, {ctx.sign}", m["avg_monthly_pnl"], mo),
        ("Месяцев с торговлей", m["months_traded"], "0"),
        ("Среднее время в позиции, мин", round(m["avg_duration_min"]) if m["avg_duration_min"] else None, "0"),
    ]:
        row = kv(ws, row, label, val, fmt)
    row = section(ws, row + 1, "РИСК И ДИСЦИПЛИНА")
    for label, val, fmt in [
        ("Макс. просадка от пика, %", m["max_drawdown"], PCT),
        ("Макс. серия побед подряд", m["max_win_streak"], "0"),
        ("Макс. серия поражений подряд", m["max_loss_streak"], "0"),
        ("Соблюдение торгового плана, %", m["plan_followed_pct"], PCT),
        ("Средний риск на сделку, %", m["avg_risk"], PCT),
        ("Дней с превышением дневного лимита", m["days_limit_exceeded"], "0"),
        ("Недель с превышением недельного лимита", m["weeks_limit_exceeded"], "0"),
        ("Кварталов с превышением лимита", m["quarters_limit_exceeded"], "0"),
        ("Сделок при уже превышенном лимите", m["violations"], "0"),
        ("Открытых позиций", m["open_trades"], "0"),
        (f"Риск по открытым позициям, {ctx.sign}", m["open_risk"], mo),
        ("Пропущенных сетапов", m["missed_trades"], "0"),
        ("Упущенный результат пропущенных, R", m["missed_r"], R_FMT),
    ]:
        row = kv(ws, row, label, val, fmt)
    row = section(ws, row + 1, "ДВИЖЕНИЯ СРЕДСТВ")
    row = kv(ws, row, f"Пополнения, {ctx.sign}", m["deposits"], mo)
    row = kv(ws, row, f"Выводы и выплаты, {ctx.sign}", m["withdrawals"], mo)
    row = section(ws, row + 1, "РАЗБИВКА ПО ВАЛЮТАМ")
    for c in m["currencies"]:
        row = kv(ws, row, f"Сделок в {c['currency']}", c["trades"], "0")
        row = kv(ws, row, f"Чистый P&L {c['currency']}-сделок, {CCY_SIGN.get(c['currency'], c['currency'])}",
                 c["pnl_trade_ccy"], money_fmt(c["currency"]))
        if c["currency"] != ctx.ccy:
            row = kv(ws, row, f"Чистый P&L {c['currency']}-сделок в пересчёте, {ctx.sign}", c["pnl_base"], mo)
            row = kv(ws, row, f"Средний курс пересчёта {c['currency']}-сделок", c["avg_rate"], "0.0000")
    for r in range(4, row):
        label = str(ws.cell(row=r, column=1).value or "")
        if "P&L" in label or "прибыль / убыток" in label or "доходность" in label.lower():
            pnl_colors(ws, f"B{r}")

    # Графики, как в исходном дашборде
    if n_journal:
        jr = wb["Журнал сделок"]
        ch = LineChart()
        ch.title = f"Кривая доходности (баланс после каждой сделки), {ctx.sign}"
        ch.height, ch.width = 7.5, 18
        ch.add_data(Reference(jr, min_col=24, min_row=1, max_row=n_journal + 1), titles_from_data=True)
        ch.set_categories(Reference(jr, min_col=1, min_row=2, max_row=n_journal + 1))
        ch.legend = None
        ws.add_chart(ch, "D4")
    if "Месяц" in wb.sheetnames and wb["Месяц"].max_row > 1:
        ms = wb["Месяц"]
        bc = BarChart()
        bc.title = f"P&L по месяцам, {ctx.sign}"
        bc.height, bc.width = 7.5, 18
        bc.add_data(Reference(ms, min_col=10, min_row=1, max_row=ms.max_row), titles_from_data=True)
        bc.set_categories(Reference(ms, min_col=1, min_row=2, max_row=ms.max_row))
        bc.legend = None
        ws.add_chart(bc, "D21")


# --- Лимиты -----------------------------------------------------------------------------------------


def sheet_limits(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Лимиты")
    ws["A1"] = "РИСК-ЛИМИТЫ — КОНТРОЛЬ УБЫТКОВ"
    ws["A1"].font = TITLE_FONT
    for col, w in zip("ABCDEFGHIJ", (34, 12, 12, 17, 15, 11, 9, 15, 15, 22)):
        ws.column_dimensions[col].width = w
    row = 3
    lgs = limit_ledgers(ctx)
    for lg in lgs:
        s = lg.settings
        mo = money_fmt(lg.currency)
        if ctx.multi:
            row = section(ws, row, f"СЧЁТ «{lg.account.name}» ({lg.currency})")
        row = section(ws, row, "ПАРАМЕТРЫ ЛИМИТОВ")
        row = kv(ws, row, "Макс. убыток за день, %", s.limit_day, PCT1, True)
        row = kv(ws, row, "Макс. убыток за неделю, %", s.limit_week, PCT1, True)
        row = kv(ws, row, "Макс. убыток за квартал, %", s.limit_quarter, PCT1, True)
        row = kv(ws, row, "«Близко к лимиту» — израсходовано, %", s.near_ratio, PCT1, True)
        row = kv(ws, row, "Дата контроля", date.today(), DATE)
        st = calc.limit_status(lg.rows, s, date.today())
        row += 1
        titles = ["Период", "Начало", "Конец", "Баланс на начало\nпериода", "P&L за\nпериод", "Результат,\n%", "Лимит,\n%",
                  "Лимит убытка", "Осталось до\nлимита", "Статус"]
        data = [[p["name"].capitalize(), p["start"], p["end"], p["start_balance"], p["pnl"], p["result"], p["limit"],
                 p["limit_rub"], p["remaining"], LIMIT_RU[p["status"]]] for p in st["periods"]]
        last = write_table(ws, titles, data, [None, DATE, DATE, mo, mo, PCT, PCT1, mo, mo, None], start_row=row, filter_=False)
        status_colors(ws, f"J{row + 1}:J{last}")
        row = last + 1
        c = ws.cell(row=row, column=1, value="РЕШЕНИЕ НА ДАТУ КОНТРОЛЯ: " + st["message"]
                    + (f" (запрет до {st['blocked_until']:%d.%m.%Y})" if st["blocked_until"] else ""))
        c.font = Font(bold=True, color="C52F2F" if st["status"] == "stop" else "0B7D0B")
        row += 2
        hist = calc.limit_history(lg.rows, s)
        row = section(ws, row, "ИСТОРИЯ НАРУШЕНИЙ")
        row = kv(ws, row, "Дней с превышением дневного лимита", len(hist["days"]), "0")
        row = kv(ws, row, "Недель с превышением недельного лимита", len(hist["weeks"]), "0")
        row = kv(ws, row, "Кварталов с превышением лимита", len(hist["quarters"]), "0")
        row = kv(ws, row, "Сделок, открытых при уже превышенном лимите", len(hist["violating_trades"]), "0")
        periods = hist["quarters"] + hist["weeks"] + hist["days"]
        if periods:
            row += 1
            data = [[{"day": "День", "week": "Неделя", "quarter": "Квартал"}[p["kind"]], p["label"], p["start"], p["end"],
                     p["trades"], p["pnl"], p["return"], p["limit"], p["violations"]] for p in periods]
            row = write_table(ws, ["Тип", "Период", "Начало", "Конец", "Сделок", "P&L", "Результат, %", "Лимит, %",
                                   "Сделок-\nнарушений"], data, [None, None, DATE, DATE, "0", mo, PCT, PCT1, "0"],
                              start_row=row, filter_=False) + 1
        if hist["violating_trades"]:
            row += 1
            data = []
            for tid in hist["violating_trades"]:
                r = lg.by_id[tid]
                data.append([r.seq, r.trade.entry_at, r.trade.instrument,
                             ", ".join(calc.PERIOD_RU[k] for k in r.violation_periods), r.net_base, r.r, tid])
            row = write_table(ws, ["№", "Дата входа", "Инструмент", "Лимит был превышен", "P&L", "R", "ID"], data,
                              ["0", DATETIME, None, None, mo, R_FMT, "0"], start_row=row, filter_=False) + 1
        row += 2


# --- Цели --------------------------------------------------------------------------------------------


def sheet_goals(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Цели")
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 20
    s = ctx.ledger.settings
    g = calc.goals(ctx.ledger.rows, s, date.today())
    mo = ctx.money
    ws["A1"] = "ЦЕЛИ И ПРОГРЕСС"
    ws["A1"].font = TITLE_FONT
    row = section(ws, 3, "ПАРАМЕТРЫ ЦЕЛЕЙ")
    row = kv(ws, row, "Целевая доходность в неделю, %", s.goal_week, PCT, True)
    row = kv(ws, row, "→ подразумевает годовую доходность", g["implied_year_from_week"], PCT)
    row = kv(ws, row, "Целевая доходность в год, %", s.goal_year, PCT, True)
    row = kv(ws, row, "→ подразумевает недельную доходность", g["implied_week_from_year"], PCT)
    y = g["year"]
    row = section(ws, row + 1, "ГОДОВАЯ ЦЕЛЬ — ТЕКУЩИЙ ГОД")
    for label, val, fmt in [
        ("Год", y["year"], "0"), (f"Баланс на начало года, {ctx.sign}", y["start_balance"], mo),
        (f"Целевой баланс на конец года, {ctx.sign}", y["target_balance"], mo),
        (f"Факт. баланс сейчас, {ctx.sign}", y["actual_balance"], mo), (f"Осталось до цели, {ctx.sign}", y["remaining"], mo),
        ("Доходность с начала года, %", y["return"], PCT),
        ("Выполнение годовой цели (баланс / целевой баланс), %", y["progress_balance"], PCT),
        ("Прогресс по доходности, %", y["progress_return"], PCT), ("Статус", GOAL_RU[y["status"]], None),
        ("Сделок в этом году", y["trades"], "0"),
    ]:
        row = kv(ws, row, label, val, fmt)
    w = g["week"]
    row = section(ws, row + 1, "НЕДЕЛЬНАЯ ЦЕЛЬ — ТЕКУЩАЯ НЕДЕЛЯ")
    for label, val, fmt in [
        ("Неделя", w["label"], None), ("Факт. доходность за неделю, %", w["return"], PCT),
        ("Целевая доходность за неделю, %", w["goal_return"], PCT), ("Выполнение недельной цели, %", w["progress_return"], PCT),
        (f"P&L недели, {ctx.sign}", w["pnl"], mo), ("Статус", GOAL_RU[w["status"]], None), ("Сделок за неделю", w["trades"], "0"),
    ]:
        row = kv(ws, row, label, val, fmt)
    if g["last_journal_week"]:
        lw = g["last_journal_week"]
        row = section(ws, row + 1, "ПОСЛЕДНЯЯ НЕДЕЛЯ ЖУРНАЛА")
        row = kv(ws, row, "Неделя", lw["label"])
        row = kv(ws, row, "Факт. доходность за неделю, %", lw["return"], PCT)
        row = kv(ws, row, "Выполнение цели, %", lw["goal_progress"], PCT)
        row = kv(ws, row, "Статус", GOAL_RU[lw["goal_status"]])
    row = section(ws, row + 1, "СВОДКА ПО ВСЕМ НЕДЕЛЯМ")
    row = kv(ws, row, "Недель с выполнением цели (баланс ≥ траектории), %", g["weeks_above_goal_pct"], PCT)
    row = kv(ws, row, "Недель с доходностью ≥ недельной цели, %", g["weeks_above_weekly_target_pct"], PCT)
    row = kv(ws, row, "Средняя факт. доходность в неделю, %", g["avg_week_return"], PCT)
    if g["weeks"]:
        start = row + 2
        data = [[x["label"], x["start"], x["return"], x["goal_return"], x["end_balance"], x["goal_balance"],
                 GOAL_RU[x["goal_status"]]] for x in g["weeks"]]
        last = write_table(ws, ["Неделя", "Начало", "Доходность", "Цель, %", "Баланс на конец", "Целевой баланс", "Статус"],
                           data, [None, DATE, PCT, PCT, mo, mo, None], start_row=start, filter_=False)
        ch = LineChart()
        ch.title = "Факт vs Цель — баланс по неделям"
        ch.height, ch.width = 8, 20
        ch.add_data(Reference(ws, min_col=5, max_col=6, min_row=start, max_row=last), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=start + 1, max_row=last))
        ws.add_chart(ch, "D3")


# --- Листы периодов ------------------------------------------------------------------------------------

PERIOD_HEADERS = {
    "day": ["Дата", "День недели", "Кол-во\nсделок", "Прибыль-\nных", "Убыточ-\nных", "Win rate,\n%", "Баланс на\nначало дня, ₽",
            "Баланс на\nконец дня, ₽", "P&L за\nдень, ₽", "Доходность\nза день, %", "Средний R", "Лучшая\nсделка, ₽",
            "Худшая\nсделка, ₽", "Просадка\n(мин.), %", "Соблюдение\nплана, %", "Лимит убытка\nза день, %", "Статус лимита\nдня"],
    "week": ["№\nнедели", "Неделя", "Начало\nнедели", "Конец\nнедели", "Кол-во\nсделок", "Прибыль-\nных", "Убыточ-\nных",
             "Win rate,\n%", "Баланс на начало\nнедели, ₽", "P&L за\nнеделю, ₽", "Баланс на конец\nнедели, ₽",
             "Доходность\nза неделю, %", "Средний R", "Лучшая\nсделка, ₽", "Худшая\nсделка, ₽", "Профит-\nфактор",
             "Макс. просадка\nза неделю, %", "Целевая доход-\nность за неделю, %", "Целевой баланс\nна конец недели, ₽",
             "Выполнение\nцели, %", "Статус", "Лимит убытка\nза неделю, %", "Статус лимита\nнедели"],
}
_COMMON_TAIL = ["Кол-во\nсделок", "Прибыль-\nных", "Убыточ-\nных", "Win rate,\n%", "Баланс на начало\n{g}, ₽",
                "Баланс на конец\n{g}, ₽", "P&L за\n{a}, ₽", "Доходность\nза {a}, %", "Средний R", "Лучшая\nсделка, ₽",
                "Худшая\nсделка, ₽", "Профит-\nфактор", "Макс. просадка\nза {a}, %", "Соблюдение\nплана, %"]
for _k, _n, _g, _a in (("month", "Месяц", "месяца", "месяц"), ("quarter", "Квартал", "квартала", "квартал"),
                       ("year", "Год", "года", "год")):
    PERIOD_HEADERS[_k] = [_n, f"Начало\n{_g}", f"Конец\n{_g}"] + [x.format(g=_g, a=_a) for x in _COMMON_TAIL]
PERIOD_HEADERS["quarter"] += ["Лимит убытка\nза квартал, %", "Лимит\nубытка, ₽", "Статус лимита\nквартала"]
PERIOD_HEADERS["year"] += ["Целевая доход-\nность за год, %", "Целевой баланс\nна конец года, ₽", "Выполнение\nцели, %", "Статус"]
PERIOD_EXTRA = ["Сумма R", "Среднее время\nв позиции, мин", "Движения\nсредств, ₽", "Сделок-\nнарушений"]
PERIOD_SHEETS = [("day", "День"), ("week", "Неделя"), ("month", "Месяц"), ("quarter", "Квартал"), ("year", "Год")]


def _period_values(kind: str, p: dict, hide_limits: bool) -> list:
    lim = (lambda v: None) if hide_limits else (lambda v: v)
    status = None if hide_limits or not p.get("limit_status") else LIMIT_RU[p["limit_status"]]
    if kind == "quarter" and not hide_limits and not p["trades"]:
        status = "—"
    common = [p["trades"], p["wins"], p["losses"], p["win_rate"], p["start_balance"], p["end_balance"], p["pnl"], p["return"],
              p["avg_r"], p["best_trade"], p["worst_trade"], p["profit_factor"], p["max_drawdown"], p["plan_followed_pct"]]
    if kind == "day":
        vals = [p["start"], p["weekday"], p["trades"], p["wins"], p["losses"], p["win_rate"], p["start_balance"],
                p["end_balance"], p["pnl"], p["return"], p["avg_r"], p["best_trade"], p["worst_trade"], p["max_drawdown"],
                p["plan_followed_pct"], lim(p.get("limit")), status]
    elif kind == "week":
        vals = [p.get("week_no"), p["label"], p["start"], p["end"], p["trades"], p["wins"], p["losses"], p["win_rate"],
                p["start_balance"], p["pnl"], p["end_balance"], p["return"], p["avg_r"], p["best_trade"], p["worst_trade"],
                p["profit_factor"], p["max_drawdown"], p.get("goal_return"), p.get("goal_balance"), p.get("goal_progress"),
                GOAL_RU.get(p.get("goal_status")), lim(p.get("limit")), status]
    elif kind == "year":
        vals = [p["start"].year, p["start"], p["end"]] + common + [
            p.get("goal_return"), p.get("goal_balance"), p.get("goal_progress"), GOAL_RU.get(p.get("goal_status"))]
    else:
        vals = [p["label"], p["start"], p["end"]] + common
        if kind == "quarter":
            vals += [lim(p.get("limit")), lim(p.get("limit_rub")), status]
    dur = p.get("avg_duration_min")
    return vals + [p["total_r"], round(dur) if dur else None, p.get("flows") or None, p["violations"]]


def _period_formats(kind: str, mo: str) -> list[str | None]:
    common = ["0", "0", "0", PCT1, mo, mo, mo, PCT, "0.00", mo, mo, "0.00", PCT, PCT1]
    if kind == "day":
        f = [DATE, None, "0", "0", "0", PCT1, mo, mo, mo, PCT, "0.00", mo, mo, PCT, PCT1, PCT1, None]
    elif kind == "week":
        f = ["0", None, DATE, DATE, "0", "0", "0", PCT1, mo, mo, mo, PCT, "0.00", mo, mo, "0.00", PCT, PCT, mo, PCT1, None,
             PCT1, None]
    elif kind == "year":
        f = ["0", DATE, DATE] + common + [PCT, mo, PCT1, None]
    else:
        f = [None, DATE, DATE] + common + ([PCT1, mo, None] if kind == "quarter" else [])
    return f + [R_FMT, "0", mo, "0"]


def sheet_periods(wb: Workbook, ctx: Ctx) -> None:
    for kind, title in PERIOD_SHEETS:
        ws = wb.create_sheet(title)
        table = calc.period_table(kind, ctx.rows, ctx.ledger.settings, ctx.ledger.rows)
        titles = [ctx.h(x) for x in PERIOD_HEADERS[kind] + PERIOD_EXTRA]
        data = [_period_values(kind, p, ctx.multi) for p in table]
        last = write_table(ws, titles, data, _period_formats(kind, ctx.money))
        if last >= 2:
            pnl_col = {"day": "I", "week": "J"}.get(kind, "J")
            pnl_colors(ws, f"{pnl_col}2:{pnl_col}{last}")
            for j, t in enumerate(titles, start=1):
                if t.startswith("Статус"):
                    col = get_column_letter(j)
                    status_colors(ws, f"{col}2:{col}{last}")
                    ws.conditional_formatting.add(f"{col}2:{col}{last}", FormulaRule(
                        formula=[f'ISNUMBER(SEARCH("Выше",{col}2))'], fill=POS_FILL))
                    ws.conditional_formatting.add(f"{col}2:{col}{last}", FormulaRule(
                        formula=[f'ISNUMBER(SEARCH("Ниже",{col}2))'], fill=NEG_FILL))


# --- Разбивки и данные графиков ---------------------------------------------------------------------------

BREAKDOWNS = [
    ("grade", "Оценка сетапа"), ("setup", "Сетап"), ("instrument", "Инструмент"), ("direction", "Направление"),
    ("timeframe", "Таймфрейм входа"), ("style", "Стиль торговли"), ("execution", "Модель входа"), ("tag", "Тег"),
    ("weekday", "День недели"), ("hour", "Час входа"), ("currency", "Валюта сделки"), ("plan", "Соблюдение плана"),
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
    mo = ctx.money
    setups = {s.name: s.description for s in ctx.session.scalars(select(Setup))}
    row = 1
    for field, title in BREAKDOWNS:
        if field == "account" and not ctx.multi:
            continue
        items = calc.breakdown_by(ctx.rows, field)
        if not items:
            continue
        ws.cell(row=row, column=1, value=f"ПО: {title.upper()}").font = SECTION_FONT
        titles = [title, "Сделок", "Прибыльных", "Убыточных", "Win rate", "Средний R", "Сумма R", f"P&L, {ctx.sign}",
                  f"Средний P&L, {ctx.sign}", "Профит-фактор", "Соблюдение плана", "Среднее время, мин"]
        if field == "setup":
            titles.append("Описание сетапа")
        data = []
        for g in items:
            vals = [_bd_key(field, g["key"]), g["trades"], g["wins"], g["losses"], g["win_rate"], g["avg_r"], g["total_r"],
                    g["pnl"], g["avg_pnl"], g["profit_factor"], g["plan_followed_pct"],
                    round(g["avg_duration_min"]) if g.get("avg_duration_min") else None]
            if field == "setup":
                vals.append(setups.get(g["key"]))
            data.append(vals)
        last = write_table(ws, titles, data, [None, "0", "0", "0", PCT1, R_FMT, R_FMT, mo, mo, "0.00", PCT1, "0", None],
                           start_row=row + 1, filter_=False)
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
    ch = calc.chart_series(ctx.rows, ctx.ledger.settings, ctx.ledger.rows, ctx.window)
    mo = ctx.money
    # 1. По сделкам: кумулятивный R и скользящие метрики
    data = [[e["seq"], e["at"], e["balance"], e["peak"], e["drawdown"], e["cum_r"], ro["win_rate"] if ro["full"] else None,
             ro["avg_r"] if ro["full"] else None]
            for e, ro in zip(ch["equity"], ch["rolling"])]
    last = write_table(ws, ["№", "Дата входа", f"Баланс, {ctx.sign}", f"Пик, {ctx.sign}", "Просадка от пика",
                            "Накопленный R", f"Win rate (скольз. {ctx.window})", f"Средний R (скольз. {ctx.window})"],
                       data, ["0", DATETIME, mo, mo, PCT, R_FMT, PCT1, R_FMT], widths=[7, 16, 15, 15, 12, 13, 15, 15])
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
    for i, b in enumerate(ch["r_hist"], start=3):
        ws.cell(row=i, column=col, value=b["from"])
        ws.cell(row=i, column=col + 1, value=b["to"])
        ws.cell(row=i, column=col + 2, value=b["count"])
    if ch["r_hist"]:
        bc = BarChart()
        bc.title = "Распределение R"
        bc.height, bc.width = 7, 16
        end = 2 + len(ch["r_hist"])
        bc.add_data(Reference(ws, min_col=col + 2, min_row=2, max_row=end), titles_from_data=True)
        bc.set_categories(Reference(ws, min_col=col, min_row=3, max_row=end))
        bc.legend = None
        ws.add_chart(bc, "T32")
    # 3. Серии
    col = 14
    ws.cell(row=1, column=col, value="Серии побед и поражений").font = SECTION_FONT
    header_row_at(ws, 2, col, ["Тип", "Длина", "Сделки №", f"P&L, {ctx.sign}"])
    for i, sr in enumerate(ch["streaks"], start=3):
        ws.cell(row=i, column=col, value={"win": "Победы", "loss": "Поражения", "be": "БУ"}[sr["type"]])
        ws.cell(row=i, column=col + 1, value=sr["length"])
        ws.cell(row=i, column=col + 2, value=f"{sr['start_seq']}–{sr['end_seq']}")
        ws.cell(row=i, column=col + 3, value=sr["pnl"]).number_format = mo
    # 4. День недели × час
    hm_row = max(last, 3 + len(ch["streaks"]), 3 + len(ch["r_hist"])) + 3
    ws.cell(row=hm_row, column=1, value=f"День недели × час входа: сделок / P&L, {ctx.sign} / средний R").font = SECTION_FONT
    hours = sorted({c["hour"] for c in ch["heatmap"]})
    header_row_at(ws, hm_row + 1, 1, ["День"] + [f"{h:02d}:00" for h in hours])
    cells = {(c["weekday"], c["hour"]): c for c in ch["heatmap"]}
    for wd in range(7):
        r = hm_row + 2 + wd
        ws.cell(row=r, column=1, value=calc.WEEKDAYS_RU[wd])
        for j, h in enumerate(hours, start=2):
            c = cells.get((wd, h))
            if c:
                ws.cell(row=r, column=j, value=f"{c['trades']} / {c['pnl']:,.0f} / {c['avg_r']:+.2f}R".replace(",", " "))
    for coln in range(10, 18):
        ws.column_dimensions[get_column_letter(coln)].width = 12


def header_row_at(ws: Worksheet, row: int, col: int, titles: list[str]) -> None:
    for j, t in enumerate(titles):
        c = ws.cell(row=row, column=col + j, value=t)
        c.fill, c.font, c.alignment = HEAD_FILL, HEAD_FONT, WRAP


# --- Счета, движения средств, заметки, справочники, курсы ------------------------------------------------


def sheet_accounts(wb: Workbook, ctx: Ctx) -> None:
    from ..api.accounts import portfolio

    ws = wb.create_sheet("Счета")
    pf = portfolio(ctx.session)
    titles = ["Счёт", "Валюта", "Брокер / проп", "Статус", "Описание", "Архив", "Начальный\nдепозит", "Баланс", "P&L",
              "Доходность", "Win rate", "Макс.\nпросадка", "Сделок", "Открытых", "Пополнения", "Выводы", "Выплаты",
              "Баланс в RUB", "Баланс в USD", "Баланс в USDT", "Лимит\nдня", "Лимит\nнедели", "Лимит\nквартала",
              "Близко к\nлимиту от", "Риск A+", "Риск A", "Риск B+", "Риск B", "Цель\nв неделю", "Цель\nв год"]
    data, fmts_rows = [], []
    for a in pf["accounts"]:
        gr = a["grade_risk"] or {}
        data.append([a["name"], a["base_currency"], a["broker"], settings_svc.ACCOUNT_STATUSES.get(a["status"], a["status"]),
                     a["description"], "Да" if a["archived"] else "Нет", a["initial_deposit"], a["balance"], a["pnl"],
                     a["return"], a["win_rate"], a["max_drawdown"], a["trades"], a["open_trades"], a["deposits"],
                     a["withdrawals"], a["payouts"], a["balance_in"]["RUB"], a["balance_in"]["USD"], a["balance_in"]["USDT"],
                     a["limit_day"], a["limit_week"], a["limit_quarter"], a["near_ratio"], gr.get("A+"), gr.get("A"),
                     gr.get("B+"), gr.get("B"), a["goal_week"], a["goal_year"]])
        fmts_rows.append(money_fmt(a["base_currency"]))
    fmts = [None] * 6 + ["#,##0.00"] * 3 + [PCT, PCT1, PCT, "0", "0"] + ["#,##0.00"] * 3 + [
        money_fmt("RUB"), money_fmt("USD"), money_fmt("USDT")] + [PCT1] * 4 + [PCT] * 4 + [PCT] * 2
    last = write_table(ws, titles, data, fmts)
    for i, f in enumerate(fmts_rows, start=2):
        for col in ("G", "H", "I", "O", "P", "Q"):
            ws[f"{col}{i}"].number_format = f
    r = last + 2
    ws.cell(row=r, column=1, value=f"Курс USD/RUB на {pf['date']:%d.%m.%Y}: {pf['usd_rub']:.4f} "
                                   f"({'ЦБ РФ' if pf['rate_source'] == 'cbr' else 'по умолчанию'}); USDT = USD")
    r += 1
    for k, label in (("RUB", "₽"), ("USD", "$"), ("USDT", "USDT")):
        ws.cell(row=r, column=1, value=f"Портфель в {k}")
        c = ws.cell(row=r, column=2, value=pf["totals"][k])
        c.number_format = money_fmt(k)
        ws.cell(row=r, column=3, value=f"P&L в {k}")
        c = ws.cell(row=r, column=4, value=pf["totals_pnl"][k])
        c.number_format = money_fmt(k)
        r += 1
    ws.column_dimensions["A"].width = 26


def sheet_cash_flows(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Движения средств")
    data = []
    for a in ctx.ledger.accounts:
        for f in a.cash_flows:
            data.append([a.name, f.at, FLOW_RU.get(f.kind, f.kind), f.amount, a.base_currency, f.comment, f.id])
    data.sort(key=lambda x: x[1])
    write_table(ws, ["Счёт", "Дата", "Тип", "Сумма", "Валюта", "Комментарий", "ID"], data,
                [None, DATETIME, None, "#,##0.00;\\-#,##0.00", None, None, "0"], widths=[24, 16, 14, 14, 9, 40, 7])
    if data:
        pnl_colors(ws, f"D2:D{len(data) + 1}")


def sheet_notes(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Заметки")
    notes = ctx.session.scalars(select(Note).order_by(Note.period_start, Note.created_at)).all()
    data = []
    for n in notes:
        imgs = sorted(set(re.findall(r'src="(/media/[^"]+)"', n.content_html or "")))
        last_used = max((t.entry_at for t in n.trades), default=None)
        data.append([
            settings_svc.NOTE_TYPES.get(n.type, n.type), n.title, n.period_start, n.period_end,
            settings_svc.NOTE_BIAS.get(n.bias) if n.bias else None, n.instrument.symbol if n.instrument else None,
            ", ".join(t.name for t in n.tags) or None,
            ", ".join(f"ID {t.id} {t.instrument.symbol if t.instrument else ''} {t.entry_at:%d.%m.%Y}" for t in n.trades) or None,
            len(n.trades), last_used, "Да" if n.archived else "Нет", n.created_at, n.updated_at,
            _sheet_cell_text(n.content_text),
            "\n".join(f"http://{config.HOST}:{config.PORT}{x}" for x in imgs) or None, n.id,
        ])
    last = write_table(ws, ["Тип", "Заголовок", "Период с", "Период по", "Настрой", "Инструмент", "Теги", "Связанные сделки",
                            "Популяр-\nность", "Последнее\nиспользование", "Архив", "Создано", "Изменено", "Текст",
                            "Картинки", "ID"], data,
                       [None, None, DATE, DATE, None, None, None, None, "0", DATETIME, None, DATETIME, DATETIME, None, None,
                        "0"], widths=[20, 30, 11, 11, 12, 12, 16, 30, 9, 15, 7, 15, 15, 90, 40, 6])
    for i in range(2, last + 1):
        ws[f"N{i}"].alignment = TOP
        ws[f"H{i}"].alignment = TOP
        ws.row_dimensions[i].height = 120


def sheet_dictionaries(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Справочники")
    s = ctx.session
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

    block("Сетапы", ["Сетап", "Описание"], [[x.name, x.description] for x in s.scalars(select(Setup).order_by(Setup.name))],
          [26, 40])
    block("Теги", ["Тег", "Цвет"], [[x.name, x.color] for x in s.scalars(select(Tag).order_by(Tag.name))], [18, 9])
    block("Инструменты", ["Тикер", "Биржа", "Описание", "Тип", "Валюта", "Избранное"],
          [[x.symbol, x.exchange, x.description, x.type, x.currency, "★" if x.favorite else None]
           for x in s.scalars(select(Instrument).order_by(Instrument.symbol))], [12, 10, 28, 9, 8, 9])
    for kind, title in settings_svc.ATTR_KINDS.items():
        block(title, [title], [[x.name] for x in s.scalars(
            select(TradeAttr).where(TradeAttr.kind == kind).order_by(TradeAttr.position))], [18])
    tpl = settings_svc.get_templates(s)
    custom = {t.type for t in s.scalars(select(NoteTemplate))}
    from ..api.notes import html_to_text

    names = {**settings_svc.NOTE_TYPES, **settings_svc.TEMPLATE_TYPES}
    block("Шаблоны", ["Шаблон", "Изменён", "Разделы"],
          [[names.get(k, k), "Да" if k in custom else "Нет", html_to_text(v)] for k, v in tpl.items()], [24, 9, 60])


def sheet_fx(wb: Workbook, ctx: Ctx) -> None:
    ws = wb.create_sheet("Курсы ЦБ")
    rates = ctx.session.scalars(select(FxRate).order_by(FxRate.date)).all()
    write_table(ws, ["Дата", "Курс USD/RUB", "Дата установки ЦБ"], [[r.date, r.rate, r.cbr_date] for r in rates],
                [DATE, "0.0000", DATE], widths=[12, 14, 18])


# --- Сборка ---------------------------------------------------------------------------------------------


def build_xlsx(ctx: Ctx, with_images: bool = True) -> bytes:
    wb = Workbook()
    m = summary_with_extras(ctx)
    # Порядок листов как в исходной книге, затем дополнительные
    wb.active.title = "Дашборд"
    sheet_limits(wb, ctx)
    sheet_goals(wb, ctx)
    n_journal = sheet_journal(wb, ctx)
    sheet_screens(wb, ctx, with_images)
    sheet_periods(wb, ctx)
    sheet_dashboard(wb, ctx, m, n_journal)
    sheet_breakdowns(wb, ctx)
    sheet_charts_data(wb, ctx)
    sheet_accounts(wb, ctx)
    sheet_cash_flows(wb, ctx)
    sheet_notes(wb, ctx)
    sheet_dictionaries(wb, ctx)
    sheet_fx(wb, ctx)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --- CSV: тот же состав столбцов, что и «Журнал сделок» --------------------------------------------------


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
    for t, r in journal_items(ctx):
        w.writerow([_ru(v) for v in journal_values(ctx, t, r, None)])
    return buf.getvalue().encode("utf-8-sig")


def filters_text(f: trades_svc.Filters) -> str:
    parts = []
    if f.date_from or f.date_to:
        parts.append(f"даты {f.date_from or '…'} – {f.date_to or '…'}")
    for label, vals in (("инструменты", f.instruments), ("сетапы", f.setups), ("оценки", f.grades),
                        ("валюты", f.currencies), ("направления", f.directions), ("теги", f.tags),
                        ("ТФ", f.timeframes), ("стили", f.styles), ("модели", f.executions)):
        if vals:
            parts.append(f"{label}: {', '.join(vals)}")
    if f.outcome:
        parts.append(f"итог: {f.outcome}")
    if f.plan:
        parts.append(f"план: {f.plan}")
    if f.copies:
        parts.append("без копий")
    if f.last:
        parts.append(f"последние {f.last}")
    return "; ".join(parts)

