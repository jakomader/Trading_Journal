"""Экспорт в .xlsx (несколько листов, русские заголовки, форматы) и .csv (UTF-8 BOM, «;»)."""
from __future__ import annotations

import csv
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .. import calc, config
from . import trades as trades_svc

CCY_FMT = {"RUB": '#,##0.00 "₽"', "USD": '"$"#,##0.00', "USDT": '#,##0.00 "USDT"'}
PCT = "0.00%"
NUM = "#,##0.########"
DIRECTION_RU = {"long": "Лонг", "short": "Шорт"}
STATUS_RU = {calc.STATUS_OK: "✅ В норме", calc.STATUS_NEAR: "⚠ Близко к лимиту", calc.STATUS_STOP: "⛔ Превышен — стоп",
             None: "—"}
GOAL_RU = {calc.GOAL_ABOVE: "✓ Выше цели", calc.GOAL_NEAR: "≈ Около цели", calc.GOAL_BELOW: "↓ Ниже цели"}
FX_SOURCE_RU = {"fixed": "без пересчёта", "manual": "вручную", "cbr": "ЦБ РФ", "default": "по умолчанию"}

HEAD_FILL = PatternFill("solid", fgColor="1F2A44")
HEAD_FONT = Font(bold=True, color="FFFFFF")


def media_url(rel: str) -> str:
    return f"http://{config.HOST}:{config.PORT}/media/{rel}"


def trade_columns(ccy: str) -> list[tuple[str, str | None, callable]]:
    """(заголовок, формат, функция(trade, row))."""
    money = CCY_FMT.get(ccy, NUM)
    return [
        ("№", None, lambda t, r: r.seq),
        ("Счёт", None, lambda t, r: t.account.name),
        ("Дата входа", "dd.mm.yyyy hh:mm", lambda t, r: t.entry_at),
        ("Дата выхода", "dd.mm.yyyy hh:mm", lambda t, r: t.exit_at),
        ("День недели", None, lambda t, r: calc.WEEKDAYS_RU[t.entry_at.weekday()]),
        ("Инструмент", None, lambda t, r: t.instrument.symbol),
        ("Биржа", None, lambda t, r: t.instrument.exchange),
        ("Направление", None, lambda t, r: DIRECTION_RU.get(t.direction, t.direction)),
        ("Сетап", None, lambda t, r: t.setup.name if t.setup else None),
        ("Оценка", None, lambda t, r: t.grade),
        ("Таймфрейм входа", None, lambda t, r: t.timeframe.name if t.timeframe else None),
        ("Стиль", None, lambda t, r: t.style.name if t.style else None),
        ("Модели входа", None, lambda t, r: ", ".join(e.name for e in t.executions)),
        ("Длительность, мин", "0", lambda t, r: r.trade.duration_min),
        ("Результат в R (ввод)", "0.00", lambda t, r: t.result_r),
        ("Копия сделки №", None, lambda t, r: t.parent_id),
        ("Валюта сделки", None, lambda t, r: t.currency),
        ("Курс USD/RUB", "0.0000", lambda t, r: t.usd_rub),
        ("Источник курса", None, lambda t, r: FX_SOURCE_RU.get(t.fx_source, t.fx_source)),
        ("Курс расчёта", "0.000000", lambda t, r: t.fx_rate),
        (f"Депозит до сделки, {ccy}", money, lambda t, r: r.deposit_before),
        ("Риск, % от депозита", PCT, lambda t, r: t.risk_pct),
        (f"Риск в деньгах, {ccy}", money, lambda t, r: r.risk_base),
        ("Риск в валюте сделки", NUM, lambda t, r: r.risk_ccy),
        ("Цена входа", NUM, lambda t, r: t.entry_price),
        ("Цена выхода", NUM, lambda t, r: t.exit_price),
        ("Стоп-лосс", NUM, lambda t, r: t.stop_loss),
        ("Объём позиции", NUM, lambda t, r: t.volume),
        ("Результат P&L (в валюте сделки)", NUM, lambda t, r: t.pnl),
        ("Комиссия (в валюте сделки)", NUM, lambda t, r: t.commission),
        ("Чистый P&L (в валюте сделки)", NUM, lambda t, r: r.net_pnl),
        (f"Чистый P&L, {ccy}", money, lambda t, r: r.net_base),
        ("R-мультипликатор", "0.00", lambda t, r: r.r),
        ("Доходность сделки, %", PCT, lambda t, r: r.ret),
        (f"Депозит после сделки, {ccy}", money, lambda t, r: r.deposit_after),
        ("Итог", None, lambda t, r: calc.OUTCOME_RU[r.outcome]),
        ("Соблюдение плана", None, lambda t, r: {True: "Да", False: "Нет"}.get(t.plan_followed)),
        ("Комментарий", None, lambda t, r: t.comment),
        ("Теги", None, lambda t, r: ", ".join(x.name for x in t.tags)),
        (f"Пик баланса, {ccy}", money, lambda t, r: r.peak),
        ("Просадка от пика, %", PCT, lambda t, r: r.drawdown),
        ("Результат дня, %", PCT, lambda t, r: r.day_ret),
        ("Результат недели, %", PCT, lambda t, r: r.week_ret),
        ("Результат квартала, %", PCT, lambda t, r: r.quarter_ret),
        ("Лимиты после сделки", None,
         lambda t, r: "✅ OK" if not r.limits_after else "⛔ СТОП: " + " ".join(calc.PERIOD_RU[k] for k in r.limits_after)),
        ("Сделка при превышенном лимите?", None, lambda t, r: "⛔ Да" if r.violation else "Нет"),
    ]


def _header(ws, titles: list[str]) -> None:
    ws.append(titles)
    for i, _ in enumerate(titles, start=1):
        c = ws.cell(row=1, column=i)
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        c.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 32


def _autosize(ws, widths: dict[int, int] | None = None) -> None:
    for col in ws.columns:
        idx = col[0].column
        length = max((len(str(c.value)) for c in col[:200] if c.value is not None), default=8)
        ws.column_dimensions[get_column_letter(idx)].width = (widths or {}).get(idx, min(max(10, length + 2), 48))


PERIOD_SHEETS = [("day", "День"), ("week", "Неделя"), ("month", "Месяц"), ("quarter", "Квартал"), ("year", "Год")]


def period_columns(kind: str, ccy: str):
    money = CCY_FMT.get(ccy, NUM)
    cols = [
        ("Период", None, lambda p: p["label"]),
        ("Начало", "dd.mm.yyyy", lambda p: p["start"]),
        ("Конец", "dd.mm.yyyy", lambda p: p["end"]),
    ]
    if kind == "day":
        cols.append(("День недели", None, lambda p: p.get("weekday")))
    cols += [
        ("Кол-во сделок", None, lambda p: p["trades"]),
        ("Прибыльных", None, lambda p: p["wins"]),
        ("Убыточных", None, lambda p: p["losses"]),
        ("Win rate, %", PCT, lambda p: p["win_rate"]),
        (f"Баланс на начало, {ccy}", money, lambda p: p["start_balance"]),
        (f"Баланс на конец, {ccy}", money, lambda p: p["end_balance"]),
        (f"P&L, {ccy}", money, lambda p: p["pnl"]),
        ("Доходность, %", PCT, lambda p: p["return"]),
        ("Средний R", "0.00", lambda p: p["avg_r"]),
        (f"Лучшая сделка, {ccy}", money, lambda p: p["best_trade"]),
        (f"Худшая сделка, {ccy}", money, lambda p: p["worst_trade"]),
        ("Профит-фактор", "0.00", lambda p: p["profit_factor"]),
        ("Макс. просадка, %", PCT, lambda p: p["max_drawdown"]),
        ("Соблюдение плана, %", PCT, lambda p: p["plan_followed_pct"]),
    ]
    if kind in ("day", "week", "quarter"):
        cols += [("Лимит убытка, %", PCT, lambda p: p.get("limit")),
                 (f"Лимит убытка, {ccy}", money, lambda p: p.get("limit_rub")),
                 ("Статус лимита", None, lambda p: STATUS_RU.get(p.get("limit_status"), "—"))]
    if kind in ("week", "year"):
        cols += [("Целевая доходность, %", PCT, lambda p: p.get("goal_return")),
                 (f"Целевой баланс, {ccy}", money, lambda p: p.get("goal_balance")),
                 ("Выполнение цели, %", PCT, lambda p: p.get("goal_progress")),
                 ("Статус цели", None, lambda p: GOAL_RU.get(p.get("goal_status"), "—"))]
    return cols


def _write_table(ws, cols, items, args=lambda x: (x,)) -> None:
    _header(ws, [c[0] for c in cols])
    for item in items:
        ws.append([fn(*args(item)) for _, _, fn in cols])
    for j, (_, fmt, _) in enumerate(cols, start=1):
        if fmt:
            for row in ws.iter_rows(min_row=2, min_col=j, max_col=j):
                row[0].number_format = fmt


def build_xlsx(ledger: trades_svc.Ledger, rows: list[calc.Row]) -> bytes:
    ccy = ledger.currency
    wb = Workbook()
    ws = wb.active
    ws.title = "Сделки"
    cols = trade_columns(ccy)
    _write_table(ws, cols, rows, lambda r: (ledger.trades[r.id], r))
    # Скриншоты — гиперссылками
    shot_col = len(cols) + 1
    ws.cell(row=1, column=shot_col, value="Скриншоты").fill = HEAD_FILL
    ws.cell(row=1, column=shot_col).font = HEAD_FONT
    for i, r in enumerate(rows, start=2):
        t = ledger.trades[r.id]
        for k, m in enumerate(t.media):
            link = media_url(m.file_path) if m.file_path else m.source_url
            if not link:
                continue
            c = ws.cell(row=i, column=shot_col + k, value=f"📷 {m.caption or m.kind}")
            c.hyperlink = link
            c.font = Font(color="2F6FED", underline="single")
    _autosize(ws)

    for kind, title in PERIOD_SHEETS:
        wsp = wb.create_sheet(title)
        _write_table(wsp, period_columns(kind, ccy), calc.period_table(kind, rows, ledger.settings, ledger.rows))
        _autosize(wsp)

    # Лимиты: статус на сегодня по каждому счёту и история нарушений
    wl = wb.create_sheet("Лимиты")
    _header(wl, ["Счёт", "Период", "Начало", "Конец", "Баланс на начало", "P&L за период", "Результат, %",
                 "Лимит, %", "Лимит убытка", "Осталось до лимита", "Статус"])
    ledgers = list(ledger.account_ledgers.values()) or [ledger]
    for lg in ledgers:
        st = calc.limit_status(lg.rows, lg.settings, date.today())
        for p in st["periods"]:
            wl.append([lg.account.name if lg.account else "", p["name"], p["start"], p["end"], p["start_balance"],
                       p["pnl"], p["result"], p["limit"], p["limit_rub"], p["remaining"], STATUS_RU[p["status"]]])
    wl.append([])
    wl.append(["ИСТОРИЯ НАРУШЕНИЙ"])
    wl.cell(row=wl.max_row, column=1).font = Font(bold=True)
    wl.append(["Счёт", "Тип", "Период", "P&L", "Результат, %", "Сделок-нарушений"])
    for lg in ledgers:
        hist = calc.limit_history(lg.rows, lg.settings)
        for key, name in (("days", "День"), ("weeks", "Неделя"), ("quarters", "Квартал")):
            for p in hist[key]:
                wl.append([lg.account.name if lg.account else "", name, p["label"], p["pnl"], p["return"],
                           p["violations"]])
        wl.append([lg.account.name if lg.account else "", "Сделок при превышенном лимите", "", "", "",
                   len(hist["violating_trades"])])
    for row in wl.iter_rows(min_row=2):
        for c in row:
            if isinstance(c.value, float):
                c.number_format = PCT if abs(c.value) < 1 and c.column in (7, 8, 5) else CCY_FMT.get(ccy, NUM)
            elif isinstance(c.value, date):
                c.number_format = "dd.mm.yyyy"
    _autosize(wl)

    # Сводка (лист «Дашборд»)
    wsum = wb.create_sheet("Статистика", 0)
    m = calc.summary(rows, ledger.settings, ledger.rows)
    _header(wsum, ["Показатель", "Значение"])
    money = CCY_FMT.get(ccy, NUM)
    for label, value, fmt in [
        ("Валюта", ccy, None),
        ("Начальный депозит", ledger.settings.initial_deposit, money),
        ("Текущий баланс", m["current_balance"], money),
        ("Общая прибыль / убыток", m["total_pnl"], money),
        ("Общая доходность", m["total_return"], PCT),
        ("Всего сделок", m["trades"], None),
        ("Прибыльных", m["wins"], None),
        ("Убыточных", m["losses"], None),
        ("Win rate", m["win_rate"], PCT),
        ("Профит-фактор", m["profit_factor"], "0.00"),
        ("Средний R (все)", m["avg_r"], "0.00"),
        ("Средний R прибыльных", m["avg_r_win"], "0.00"),
        ("Средний R убыточных", m["avg_r_loss"], "0.00"),
        ("Матожидание на сделку", m["expectancy"], money),
        ("Средняя прибыль", m["avg_win"], money),
        ("Средний убыток", m["avg_loss"], money),
        ("Лучшая сделка", m["best_trade"], money),
        ("Худшая сделка", m["worst_trade"], money),
        ("Макс. просадка от пика", m["max_drawdown"], PCT),
        ("Макс. серия побед", m["max_win_streak"], None),
        ("Макс. серия поражений", m["max_loss_streak"], None),
        ("Соблюдение плана", m["plan_followed_pct"], PCT),
        ("Средний риск", m["avg_risk"], PCT),
        ("Сделок при превышенном лимите", m["violations"], None),
    ]:
        wsum.append([label, value])
        if fmt:
            wsum.cell(row=wsum.max_row, column=2).number_format = fmt
    for c in m["currencies"]:
        wsum.append([f"Сделок в {c['currency']}", c["trades"]])
        wsum.append([f"Чистый P&L {c['currency']}-сделок, {c['currency']}", c["pnl_trade_ccy"]])
        wsum.append([f"Чистый P&L {c['currency']}-сделок, {ccy}", c["pnl_base"]])
        wsum.cell(row=wsum.max_row, column=2).number_format = money
    _autosize(wsum, {1: 42, 2: 22})

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _ru_num(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Да" if v else "Нет"
    if isinstance(v, float):
        return f"{v:.10g}".replace(".", ",")
    if isinstance(v, int):
        return str(v)
    if hasattr(v, "strftime"):
        return v.strftime("%d.%m.%Y %H:%M") if hasattr(v, "hour") else v.strftime("%d.%m.%Y")
    return str(v)


def build_csv(ledger: trades_svc.Ledger, rows: list[calc.Row]) -> bytes:
    cols = trade_columns(ledger.currency)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([c[0] for c in cols] + ["Скриншоты"])
    for r in rows:
        t = ledger.trades[r.id]
        links = " ".join(media_url(m.file_path) if m.file_path else (m.source_url or "") for m in t.media)
        w.writerow([_ru_num(fn(t, r)) for _, _, fn in cols] + [links])
    return buf.getvalue().encode("utf-8-sig")
