"""Отчёт Excel «1 в 1» как исходная книга: шаблон assets/report_template.xlsx заполняется данными приложения.

Сохраняются оформление, объединённые ячейки, условная раскраска, подсказки ввода и графики шаблона.
Значения пишутся готовыми (расчёт приложения), дополнительные поля — справа в таблицах и блоками ниже.
"""
from __future__ import annotations

import io
import re
from copy import copy
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import openpyxl
from openpyxl.cell.cell import Cell
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .. import calc
from . import export as ex
from . import fx, settings as settings_svc

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "report_template.xlsx"


# --- Стили ---------------------------------------------------------------------------------------------


@dataclass
class Style:
    font: object
    fill: object
    border: object
    alignment: object
    number_format: str
    protection: object

    @classmethod
    def of(cls, c: Cell) -> "Style":
        return cls(copy(c.font), copy(c.fill), copy(c.border), copy(c.alignment), c.number_format, copy(c.protection))

    def apply(self, c: Cell, number_format: str | None = None) -> None:
        c.font, c.fill, c.border = copy(self.font), copy(self.fill), copy(self.border)
        c.alignment, c.protection = copy(self.alignment), copy(self.protection)
        c.number_format = number_format or self.number_format


class Report:
    def __init__(self, ctx: ex.Ctx):
        self.ctx = ctx
        self.sign = ctx.sign

    # Валюта: в шаблоне всё в ₽
    def t(self, text):
        return text.replace("₽", self.sign) if isinstance(text, str) else text

    def fmt(self, f: str) -> str:
        return f.replace("₽", self.sign) if self.sign != "₽" else f

    def put(self, ws: Worksheet, coord: str, value, number_format: str | None = None) -> None:
        c = ws[coord]
        c.value = value
        if number_format:
            c.number_format = number_format
        elif c.number_format and "₽" in c.number_format:
            c.number_format = self.fmt(c.number_format)

    def relabel(self, ws: Worksheet, max_row: int | None = None) -> None:
        """Подписи и форматы с ₽ → валюта отчёта."""
        if self.sign == "₽":
            return
        for row in ws.iter_rows(max_row=max_row or ws.max_row):
            for c in row:
                if isinstance(c.value, str) and "₽" in c.value:
                    c.value = self.t(c.value)
                if c.number_format and "₽" in c.number_format:
                    c.number_format = self.fmt(c.number_format)


def _snapshot_row(ws: Worksheet, row: int, ncols: int) -> list[Style]:
    return [Style.of(ws.cell(row=row, column=j)) for j in range(1, ncols + 1)]


def _clear_rows(ws: Worksheet, first: int) -> None:
    if ws.max_row >= first:
        ws.delete_rows(first, ws.max_row - first + 1)
    for r in [r for r in ws.row_dimensions if r >= first]:
        del ws.row_dimensions[r]


def _period(ctx: ex.Ctx, f_from: date | None, f_to: date | None) -> tuple[date, date]:
    days = [r.day for r in ctx.rows] + [t.entry_at.date() for t in ctx.others]
    start = f_from or (min(days) if days else date.today())
    end = f_to or (max(days) if days else date.today())
    return start, end


# --- Таблицы (Журнал, периоды) -------------------------------------------------------------------------


def fill_table(rep: Report, ws: Worksheet, data: list[list], n_tpl: int, extra_titles: list[str],
               extra_formats: list[str | None], extra_widths: list[float] | None = None) -> int:
    """Заполнить табличный лист шаблона: стили строки 2 шаблона на все строки, доп. столбцы справа."""
    styles = _snapshot_row(ws, 2, n_tpl)
    head_style = Style.of(ws.cell(row=1, column=n_tpl))
    row_h = ws.row_dimensions[2].height
    _clear_rows(ws, 2)
    for j, title in enumerate(extra_titles, start=n_tpl + 1):
        c = ws.cell(row=1, column=j, value=title)
        head_style.apply(c)
        ws.column_dimensions[get_column_letter(j)].width = (extra_widths or [])[j - n_tpl - 1] \
            if extra_widths and j - n_tpl - 1 < len(extra_widths) else 13
    extra_style = styles[min(len(styles) - 1, 0)]
    num_style = next((s for s in styles if s.number_format not in ("General", "@")), extra_style)
    for i, values in enumerate(data, start=2):
        for j, v in enumerate(values, start=1):
            c = ws.cell(row=i, column=j, value=v)
            if j <= n_tpl:
                styles[j - 1].apply(c, rep.fmt(styles[j - 1].number_format))
            else:
                f = extra_formats[j - n_tpl - 1] if j - n_tpl - 1 < len(extra_formats) else None
                (num_style if f else extra_style).apply(c, rep.fmt(f) if f else "General")
                c.font = copy(styles[-1].font)
        if row_h:
            ws.row_dimensions[i].height = row_h
    for c in ws[1][:n_tpl]:
        if isinstance(c.value, str):
            c.value = rep.t(c.value)
    return len(data) + 1


def sheet_journal(rep: Report, wb) -> int:
    ctx = rep.ctx
    ws = wb["Журнал сделок"]
    items = ex.journal_items(ctx)
    data = [ex.journal_values(ctx, t, r, i + 2) for i, (t, r) in enumerate(items)]
    fmts = ex.journal_formats(ctx)
    n_tpl = len(ex.JOURNAL_BASE)
    last = fill_table(rep, ws, data, n_tpl, [rep.t(x) for x in ex.JOURNAL_EXTRA], fmts[n_tpl:], ex.JOURNAL_WIDTHS[n_tpl:])
    for i in range(2, last + 1):
        link = ws[f"AC{i}"]
        if isinstance(link.value, str) and link.value.startswith("http"):
            link.hyperlink = link.value
        if ws[f"AD{i}"].value:
            ws[f"AD{i}"].hyperlink = f"#'Скрины'!G{i}"
    # подсказка ввода валюты дополняется USDT
    for dv in ws.data_validations.dataValidation:
        if dv.formula1 and "RUB,USD" in dv.formula1:
            dv.formula1 = '"RUB,USD,USDT"'
    return len(ctx.rows)


def sheet_screens(rep: Report, wb, with_images: bool) -> None:
    ctx = rep.ctx
    ws = wb["Скрины"]
    styles = _snapshot_row(ws, 2, 10)
    head = Style.of(ws["G1"])
    h = ws.row_dimensions[2].height or 180
    _clear_rows(ws, 2)
    ws["F1"].value = rep.t(ws["F1"].value)
    max_extra = 0
    for i, (t, r) in enumerate(ex.journal_items(ctx), start=2):
        m = ctx.ledger.trades[t.id]
        vals = [r.seq if r else None, t.entry_at.date(), t.instrument, ex.DIRECTION_RU.get(t.direction),
                calc.OUTCOME_RU[r.outcome] if r else ex.TRADE_STATUS_RU[t.status], r.net_base if r else None]
        files = [x for x in m.media if x.file_path]
        entry = next((x for x in files if x.kind == "entry"), None)
        exit_ = next((x for x in files if x.kind == "exit" and x is not entry), None)
        rest = [x for x in files if x is not entry and x is not exit_]
        notes = [f"{ex.KIND_RU.get(x.kind, x.kind)}: {x.caption}" for x in m.media if x.caption]
        notes += [f"Ссылка: {x.source_url}" for x in m.media if x.link_only and x.source_url]
        for j, v in enumerate(vals + [None, None, "\n".join(notes) or None, "← в журнал"], start=1):
            c = ws.cell(row=i, column=j, value=v)
            styles[j - 1].apply(c, rep.fmt(styles[j - 1].number_format))
        ws.cell(row=i, column=10).hyperlink = f"#'Журнал сделок'!A{i}"
        for col, med in [("G", entry), ("H", exit_)] + [(get_column_letter(11 + k), x) for k, x in enumerate(rest)]:
            if med is None:
                continue
            img = ex._image(ex.config.MEDIA_DIR / med.file_path) if with_images else None
            if img is not None:
                ws.add_image(img, f"{col}{i}")
            else:
                cell = ws[f"{col}{i}"]
                cell.value = cell.hyperlink = ex.media_url(med.file_path)
        max_extra = max(max_extra, len(rest))
        ws.row_dimensions[i].height = h
    for k in range(max_extra):
        c = ws.cell(row=1, column=11 + k, value="Старший ТФ /\nдругие скрины" if k == 0 else f"Скрин {k + 3}")
        head.apply(c)
        ws.column_dimensions[get_column_letter(11 + k)].width = 70


def sheet_periods(rep: Report, wb) -> dict[str, int]:
    ctx = rep.ctx
    counts = {}
    for kind, title in ex.PERIOD_SHEETS:
        ws = wb[title]
        table = calc.period_table(kind, ctx.rows, ctx.ledger.settings, ctx.ledger.rows)
        data = [ex._period_values(kind, p, ctx.multi) for p in table]
        n_tpl = len(ex.PERIOD_HEADERS[kind])
        fmts = ex._period_formats(kind, ctx.money)
        fill_table(rep, ws, data, n_tpl, [rep.t(x) for x in ex.PERIOD_EXTRA], fmts[n_tpl:], [10, 13, 14, 11])
        counts[kind] = len(data)
    return counts


# --- Дашборд ---------------------------------------------------------------------------------------------


def _extra_block(rep: Report, ws: Worksheet, start: int, title: str, rows: list[tuple[str, object, str | None]],
                 head_row: int, label_row: int) -> int:
    """Блок «заголовок + строки подпись/значение» в стиле существующих блоков листа."""
    hs = [Style.of(ws.cell(row=head_row, column=j)) for j in (1, 2)]
    ls = [Style.of(ws.cell(row=label_row, column=j)) for j in (1, 2)]
    ws.cell(row=start, column=1, value=title)
    for j in (1, 2):
        hs[j - 1].apply(ws.cell(row=start, column=j))
    ws.merge_cells(start_row=start, start_column=1, end_row=start, end_column=2)
    r = start + 1
    for label, value, f in rows:
        a, b = ws.cell(row=r, column=1, value=rep.t(label)), ws.cell(row=r, column=2, value=value)
        ls[0].apply(a)
        ls[1].apply(b, f or "General")
        r += 1
    return r + 1


def sheet_dashboard(rep: Report, wb, m: dict, n_journal: int, n_months: int, period: tuple[date, date]) -> None:
    ctx = rep.ctx
    ws = wb["Дашборд"]
    mo = ctx.money
    acc = ex.account_label(ctx)
    ws["A2"] = (f"Отчёт о торговле с {period[0]:%d.%m.%Y} по {period[1]:%d.%m.%Y} · {acc} · расчёт в {ctx.ccy}"
                + (" (сделки в других валютах пересчитаны по курсу)" if len(m["currencies"]) > 1 or
                   any(c["currency"] != ctx.ccy for c in m["currencies"]) else "")
                + f" · сформирован {datetime.now():%d.%m.%Y %H:%M}"
                + (f" · фильтр: {ctx.filters_text}" if ctx.filters_text else ""))
    rep.put(ws, "B5", ctx.ledger.settings.initial_deposit)
    default_rate = float(settings_svc.get_all(ctx.session)["default_usd_rate"])
    rep.put(ws, "B6", default_rate)
    statuses = [calc.limit_status(lg.rows, lg.settings, date.today()) for lg in ex.limit_ledgers(ctx)]
    msgs = []
    for lg, st in zip(ex.limit_ledgers(ctx), statuses):
        text = {"stop": st["message"].replace("⛔ СТОП — превышен лимит", "⛔ СТОП — ТОРГОВЛЯ ЗАПРЕЩЕНА (превышен лимит:")
                + (")" if st["status"] == "stop" else ""),
                "near": "⚠ ТОРГОВЛЯ РАЗРЕШЕНА, НО ЛИМИТ ПОЧТИ ИСЧЕРПАН — снизьте риск",
                "ok": "✅ ТОРГОВЛЯ РАЗРЕШЕНА"}[st["status"]]
        msgs.append(f"{lg.account.name}: {text}" if ctx.multi and lg.account else text)
    ws["A9"] = " · ".join(msgs)
    cur = {c["currency"]: c for c in m["currencies"]}
    values = {
        "B12": m["current_balance"], "B13": m["total_pnl"], "B14": m["total_return"], "B15": m["trades"],
        "B16": m["wins"], "B17": m["losses"], "B18": m["win_rate"], "B19": m["profit_factor"] or 0,
        "B22": m["avg_r"], "B23": m["avg_r_win"], "B24": m["avg_r_loss"], "B25": m["expectancy"], "B26": m["avg_win"],
        "B27": m["avg_loss"], "B28": m["best_trade"], "B29": m["worst_trade"],
        "B32": m["max_drawdown"], "B33": m["max_win_streak"], "B34": m["max_loss_streak"], "B35": m["plan_followed_pct"],
        "B36": m["avg_risk"], "B37": m["days_limit_exceeded"], "B38": m["weeks_limit_exceeded"],
        "B39": m["quarters_limit_exceeded"], "B40": m["violations"],
        "B43": cur.get("RUB", {}).get("trades", 0), "B44": cur.get("USD", {}).get("trades", 0),
        "B45": cur.get("RUB", {}).get("pnl_base", 0), "B46": cur.get("USD", {}).get("pnl_trade_ccy", 0),
        "B47": cur.get("USD", {}).get("pnl_base", 0), "B48": cur["USD"]["avg_rate"] if "USD" in cur else "—",
        "O7": m["wins"], "O8": m["losses"],
    }
    for coord, v in values.items():
        rep.put(ws, coord, v)
    rep.relabel(ws, 48)

    # Дополнительно: то, чего не было в исходной книге (приложение + Notion)
    usdt = cur.get("USDT")
    cur_rate = fx.current_usd_rate(ctx.session, default_rate).rate
    row = 50
    if usdt:
        row = _extra_block(rep, ws, row, "РАЗБИВКА ПО ВАЛЮТАМ: USDT", [
            ("Сделок в USDT", usdt["trades"], "0"),
            ("Чистый P&L USDT-сделок, USDT", usdt["pnl_trade_ccy"], ex.money_fmt("USDT")),
            ("Чистый P&L USDT-сделок в пересчёте, ₽", usdt["pnl_base"], mo),
            ("Средний курс пересчёта USDT-сделок", usdt["avg_rate"], "0.0000"),
        ], 42, 43)
    row = _extra_block(rep, ws, row, "СДЕЛКИ: ДОПОЛНИТЕЛЬНО", [
        ("Сделок в безубыток", m["breakeven"], "0"),
        ("Сумма R", m["total_r"], ex.R_FMT),
        ("Средняя прибыль, % депозита", m["avg_win_pct"], ex.PCT),
        ("Средний убыток, % депозита", m["avg_loss_pct"], ex.PCT),
        ("Средний P&L в месяц, ₽", m["avg_monthly_pnl"], mo),
        ("Месяцев с торговлей", m["months_traded"], "0"),
        ("Среднее время в позиции, мин", round(m["avg_duration_min"]) if m["avg_duration_min"] else None, "0"),
        ("Открытых позиций", m["open_trades"], "0"),
        ("Риск по открытым позициям, ₽", m["open_risk"], mo),
        ("Пропущенных сетапов", m["missed_trades"], "0"),
        ("Упущенный результат пропущенных, R", m["missed_r"], ex.R_FMT),
    ], 21, 22)
    row = _extra_block(rep, ws, row, "ДВИЖЕНИЯ СРЕДСТВ", [
        ("Пополнения, ₽", m["deposits"], mo),
        ("Выводы и выплаты, ₽", m["withdrawals"], mo),
    ], 42, 43)
    acc_obj = ctx.ledger.account if not ctx.ledger.is_combined else None
    _extra_block(rep, ws, row, "СЧЁТ И ОТЧЁТ", [
        ("Счёт" if acc_obj else "Счета", acc_obj.name if acc_obj else ", ".join(a.name for a in ctx.ledger.accounts), None),
        ("Валюта счёта", ctx.ccy, None),
        ("Брокер / проп", acc_obj.broker if acc_obj else None, None),
        ("Статус счёта", settings_svc.ACCOUNT_STATUSES.get(acc_obj.status) if acc_obj else None, None),
        ("Период отчёта с", period[0], ex.DATE),
        ("Период отчёта по", period[1], ex.DATE),
        ("Текущий курс USD/RUB (ЦБ)", cur_rate, "0.0000"),
        ("Сформирован", datetime.now(), ex.DATETIME),
    ], 4, 5)

    for ch in ws._charts:
        title = _chart_title(ch)
        for s in ch.series:
            if "Журнал" in (s.val.numRef.f or ""):
                _set_ref(s, f"'Журнал сделок'!$X$2:$X${max(n_journal, 1) + 1}", f"'Журнал сделок'!$A$2:$A${max(n_journal, 1) + 1}")
            elif "Месяц" in (s.val.numRef.f or ""):
                _set_ref(s, f"Месяц!$J$2:$J${max(n_months, 1) + 1}", f"Месяц!$A$2:$A${max(n_months, 1) + 1}")
            else:
                _drop_cache(s)
        if title and "₽" in title:
            _set_title(ch, rep.t(title))


# --- Графики шаблона -----------------------------------------------------------------------------------


def _drop_cache(s) -> None:
    if s.val and s.val.numRef:
        s.val.numRef.numCache = None
    if s.cat:
        if s.cat.numRef:
            s.cat.numRef.numCache = None
        if s.cat.strRef:
            s.cat.strRef.strCache = None


def _set_ref(s, val: str, cat: str) -> None:
    s.val.numRef.f = val
    if s.cat:
        ref = s.cat.numRef or s.cat.strRef
        ref.f = cat
    _drop_cache(s)


def _chart_title(ch) -> str | None:
    try:
        return "".join(r.t for p in ch.title.tx.rich.p for r in (p.r or []))
    except AttributeError:
        return None


def _set_title(ch, text: str) -> None:
    try:
        runs = [r for p in ch.title.tx.rich.p for r in (p.r or [])]
        runs[0].t = text
        for r in runs[1:]:
            r.t = ""
    except (AttributeError, IndexError):
        pass


# --- Лимиты ------------------------------------------------------------------------------------------------


def _copy_block(ws: Worksheet, first: int, last: int, dest: int) -> None:
    """Копия строк first..last (значения, стили, объединения, высоты) начиная со строки dest."""
    shift = dest - first
    for r in range(first, last + 1):
        for c in ws[r]:
            n = ws.cell(row=r + shift, column=c.column, value=c.value)
            if c.has_style:
                Style.of(c).apply(n)
        if ws.row_dimensions[r].height:
            ws.row_dimensions[r + shift].height = ws.row_dimensions[r].height
    for mr in list(ws.merged_cells.ranges):
        if first <= mr.min_row and mr.max_row <= last:
            ws.merge_cells(start_row=mr.min_row + shift, start_column=mr.min_col, end_row=mr.max_row + shift,
                           end_column=mr.max_col)


LIMIT_DECISION = {
    "stop": lambda st: "⛔ СТОП — ТОРГОВЛЯ ЗАПРЕЩЕНА (превышен лимит: "
                       + " ".join(calc.PERIOD_RU[k] for k in st["exceeded"]) + ")",
    "near": lambda st: "⚠ ТОРГОВЛЯ РАЗРЕШЕНА, НО ЛИМИТ ПОЧТИ ИСЧЕРПАН — снизьте риск",
    "ok": lambda st: "✅ ТОРГОВЛЯ РАЗРЕШЕНА",
}


def _fill_limits_block(rep: Report, ws: Worksheet, off: int, lg) -> None:
    s = lg.settings
    mo = ex.money_fmt(lg.currency)
    ws.cell(row=5 + off, column=2, value=s.limit_day)
    ws.cell(row=6 + off, column=2, value=s.limit_week)
    ws.cell(row=7 + off, column=2, value=s.limit_quarter)
    ws.cell(row=10 + off, column=2, value=date.today())
    ws.cell(row=10 + off, column=3, value="← дата формирования отчёта (в приложении статус обновляется автоматически)")
    st = calc.limit_status(lg.rows, s, date.today())
    for i, p in enumerate(st["periods"]):
        r = 13 + off + i
        for col, v in zip("BCDEFGHIJ", (p["start"], p["end"], p["start_balance"], p["pnl"], p["result"], p["limit"],
                                         p["limit_rub"], p["remaining"], ex.LIMIT_RU[p["status"]])):
            c = ws[f"{col}{r}"]
            c.value = v
            if col in "DEHI":
                c.number_format = mo
    ws.cell(row=18 + off, column=1, value=LIMIT_DECISION[st["status"]](st))
    hist = calc.limit_history(lg.rows, s)
    for i, v in enumerate((len(hist["days"]), len(hist["weeks"]), len(hist["quarters"]), len(hist["violating_trades"]))):
        ws.cell(row=21 + off + i, column=2, value=v)


def sheet_limits(rep: Report, wb) -> None:
    ctx = rep.ctx
    ws = wb["Лимиты"]
    lgs = ex.limit_ledgers(ctx)
    block = 26  # строки 1..24 шаблона + отступ
    for k in range(1, len(lgs)):
        _copy_block(ws, 1, 24, 1 + k * block)
    for k, lg in enumerate(lgs):
        off = k * block
        if ctx.multi:
            ws.cell(row=2 + off, column=1, value=f"Счёт «{lg.account.name}» ({lg.currency}) — "
                                                 "максимально допустимый убыток за день / неделю / квартал")
        _fill_limits_block(rep, ws, off, lg)
    rep.relabel(ws)
    # История: периоды с превышением и сделки-нарушения (в исходной книге — только счётчики)
    row = len(lgs) * block + 1
    head = Style.of(ws["A12"])
    body = Style.of(ws["B13"])
    label = Style.of(ws["A13"])
    for lg in lgs:
        hist = calc.limit_history(lg.rows, lg.settings)
        periods = hist["quarters"] + hist["weeks"] + hist["days"]
        mo = ex.money_fmt(lg.currency)
        title = "ПЕРИОДЫ С ПРЕВЫШЕНИЕМ ЛИМИТА" + (f" — {lg.account.name}" if ctx.multi else "")
        sec = ws.cell(row=row, column=1, value=title)
        Style.of(ws["A4"]).apply(sec)
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=10)
        row += 1
        heads = ["Тип", "Период", "Начало", "Конец", "Сделок", "P&L за период", "Результат, %", "Лимит, %",
                 "Сделок-\nнарушений", "Статус"]
        for j, h in enumerate(heads, start=1):
            head.apply(ws.cell(row=row, column=j, value=h))
        ws.row_dimensions[row].height = 31.5
        row += 1
        if not periods:
            label.apply(ws.cell(row=row, column=1, value="Нарушений нет"))
            row += 1
        for p in periods:
            vals = [{"day": "День", "week": "Неделя", "quarter": "Квартал"}[p["kind"]], p["label"], p["start"], p["end"],
                    p["trades"], p["pnl"], p["return"], p["limit"], p["violations"], "⛔ Превышен — стоп"]
            fm = [None, None, ex.DATE, ex.DATE, "0", mo, ex.PCT, ex.PCT1, "0", None]
            for j, v in enumerate(vals, start=1):
                c = ws.cell(row=row, column=j, value=v)
                (label if j == 1 else body).apply(c, fm[j - 1] or "General")
            row += 1
        row += 1
        if hist["violating_trades"]:
            sec = ws.cell(row=row, column=1, value="СДЕЛКИ ПРИ УЖЕ ПРЕВЫШЕННОМ ЛИМИТЕ"
                          + (f" — {lg.account.name}" if ctx.multi else ""))
            Style.of(ws["A4"]).apply(sec)
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=10)
            row += 1
            for j, h in enumerate(["№", "Дата входа", "Инструмент", "Лимит был превышен", "P&L", "R", "ID"], start=1):
                head.apply(ws.cell(row=row, column=j, value=h))
            row += 1
            for tid in hist["violating_trades"]:
                r = lg.by_id[tid]
                vals = [r.seq, r.trade.entry_at, r.trade.instrument,
                        ", ".join(calc.PERIOD_RU[k] for k in r.violation_periods), r.net_base, r.r, tid]
                fm = ["0", ex.DATETIME, None, None, mo, ex.R_FMT, "0"]
                for j, v in enumerate(vals, start=1):
                    (label if j == 1 else body).apply(ws.cell(row=row, column=j, value=v), fm[j - 1] or "General")
                row += 1
            row += 1


# --- Цели ---------------------------------------------------------------------------------------------------


def sheet_goals(rep: Report, wb, n_weeks: int) -> None:
    ctx = rep.ctx
    ws = wb["Цели"]
    s = ctx.ledger.settings
    g = calc.goals(ctx.ledger.rows, s, date.today())
    weeks = calc.period_table("week", ctx.ledger.rows, s, ctx.ledger.rows)
    years = calc.period_table("year", ctx.ledger.rows, s, ctx.ledger.rows)
    rep.put(ws, "B5", s.goal_week)
    rep.put(ws, "B6", g["implied_year_from_week"])
    rep.put(ws, "B7", s.goal_year)
    rep.put(ws, "B8", g["implied_week_from_year"])
    if years:  # как в книге: последний год журнала
        y = years[-1]
        vals = {"B12": y["start"].year, "B13": y["start_balance"], "B14": y["goal_balance"], "B15": y["end_balance"],
                "B16": max(y["goal_balance"] - y["end_balance"], 0), "B17": y["goal_progress"],
                "B18": ex.GOAL_RU[y["goal_status"]]}
    else:
        vals = {"B12": "—", "B13": s.initial_deposit, "B14": s.initial_deposit * (1 + s.goal_year),
                "B15": s.initial_deposit, "B16": s.initial_deposit * s.goal_year, "B17": 0, "B18": "—"}
    if weeks:  # последняя неделя журнала
        w = weeks[-1]
        vals.update({"B21": w["label"], "B22": w["return"], "B23": s.goal_week, "B24": w["goal_progress"],
                     "B25": ex.GOAL_RU[w["goal_status"]]})
        vals["B28"] = sum(1 for x in weeks if x["goal_status"] == calc.GOAL_ABOVE) / len(weeks)
        vals["B29"] = sum(x["return"] for x in weeks) / len(weeks)
    else:
        vals.update({"B21": "—", "B22": 0, "B23": s.goal_week, "B24": 0, "B25": "—", "B28": 0, "B29": 0})
    for coord, v in vals.items():
        rep.put(ws, coord, v)
    progress = vals["B17"] or 0
    rep.put(ws, "O12", min(progress, 1))
    rep.put(ws, "O13", max(1 - progress, 0))
    rep.relabel(ws, 29)
    if ctx.multi:
        ws["A2"] = "Сводно по счетам: цели взяты по умолчанию; точные цели — в выгрузке отдельного счёта"
    w = g["week"]
    y = g["year"]
    _extra_block(rep, ws, 31, "ДОПОЛНИТЕЛЬНО: ТЕКУЩИЙ ГОД И НЕДЕЛЯ", [
        (f"Текущий год ({y['year']}): доходность с начала года, %", y["return"], ex.PCT),
        ("Прогресс по доходности к годовой цели, %", y["progress_return"], ex.PCT),
        (f"Текущая неделя ({w['label']}): доходность, %", w["return"], ex.PCT),
        ("Прогресс к недельной цели, %", w["progress_return"], ex.PCT),
        ("P&L текущей недели, ₽", w["pnl"], ctx.money),
        ("Недель с доходностью ≥ недельной цели, %", g["weeks_above_weekly_target_pct"], ex.PCT),
    ], 20, 21)
    end = max(n_weeks, 1) + 1
    for ch in ws._charts:
        for s_ in ch.series:
            f = s_.val.numRef.f or ""
            m = re.search(r"Неделя!\$([A-Z]+)\$2", f)
            if m:
                _set_ref(s_, f"Неделя!${m.group(1)}$2:${m.group(1)}${end}", f"Неделя!$A$2:$A${end}")
            else:
                _drop_cache(s_)


# --- Сборка ------------------------------------------------------------------------------------------------


def build(ctx: ex.Ctx, f_from: date | None = None, f_to: date | None = None, with_images: bool = True) -> tuple[bytes, tuple[date, date]]:
    wb = openpyxl.load_workbook(TEMPLATE)
    if "Инструкция" in wb.sheetnames:
        wb.remove(wb["Инструкция"])
    rep = Report(ctx)
    period = _period(ctx, f_from, f_to)
    m = ex.summary_with_extras(ctx)
    n_journal = sheet_journal(rep, wb)
    sheet_screens(rep, wb, with_images)
    counts = sheet_periods(rep, wb)
    sheet_dashboard(rep, wb, m, n_journal, counts["month"], period)
    sheet_limits(rep, wb)
    sheet_goals(rep, wb, counts["week"])
    # Листы, которых не было в исходной книге
    ex.sheet_breakdowns(wb, ctx)
    ex.sheet_charts_data(wb, ctx)
    ex.sheet_accounts(wb, ctx)
    ex.sheet_cash_flows(wb, ctx)
    ex.sheet_notes(wb, ctx)
    ex.sheet_dictionaries(wb, ctx)
    ex.sheet_fx(wb, ctx)
    wb.active = 0
    wb.properties.title = f"Отчёт о торговле с {period[0]:%d.%m.%Y} по {period[1]:%d.%m.%Y}"
    wb.calculation.fullCalcOnLoad = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), period
