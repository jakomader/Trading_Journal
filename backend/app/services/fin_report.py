"""Отчёт Excel по личным финансам «1 в 1» как книга «Личные финансы» (assets/finance_template.xlsx).

Листы шаблона (Дашборд, Цели, Операции, Неделя, Квартал, Год) заполняются готовыми значениями приложения;
добавлены лист «Месяц» и листы кошельков, капитала, трейдинга, бюджетов, регулярных платежей, инвестиций.
Лист «Фьючерсы» исходной книги не используется: трейдинг - результат журнала сделок по торговым счетам.
"""

from __future__ import annotations

import io
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc
from .. import fincalc as fc
from ..models import Account, FinCategory, FinHolding, FinOperation, FinRecurring, Wallet
from . import export as ex
from . import finance as fin
from .report import Style, _chart_title, _extra_block, _set_ref, _set_title, fill_table

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "finance_template.xlsx"
RUB = '#,##0 "₽";[Red]-#,##0 "₽"'
RUB2 = '#,##0.00 "₽";[Red]-#,##0.00 "₽"'
OP_RU = {"income": "Доход", "expense": "Расход", "transfer": "Перевод", "invest": "Инвестиция"}
WEEKDAYS = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
TEMPLATE_INCOME = ["Зарплата", "Инвестиции (фондовый рынок)", "Крипто-трейдинг (доп.)", "Прочее"]
TRADING_RU = "Результат трейдинга"


class _Rep:
    """Совместимость с помощниками торгового отчёта: всё в рублях."""

    sign = "₽"

    @staticmethod
    def t(text):
        return text

    @staticmethod
    def fmt(f: str) -> str:
        return f


class Data:
    def __init__(self, session: Session, f_from: date | None, f_to: date | None):
        self.session = session
        self.book = fin.build_book(session)
        self.rate = fin.rate_fn(session, self.book.start)
        self.start = f_from or self.book.start
        self.end = f_to or date.today()
        self.t0 = datetime.combine(self.start, datetime.min.time())
        self.t1 = datetime.combine(self.end, datetime.max.time())
        self.defaults = fin.goal_defaults(session)
        self.tables = {}
        for kind in ("week", "month", "quarter", "year"):
            rows = fc.period_table(
                self.book,
                self.rate,
                kind,
                self.defaults[kind],
                fin.period_goals(session, kind),
                until=self.end,
            )
            self.tables[kind] = [r for r in rows if r["end"] >= self.start]
        self.summary = fc.summary(self.book, self.rate, self.t0, self.t1)
        live = self.end >= date.today()
        self.parts = fc.capital_parts(self.book, self.rate, None if live else self.t1, market=live)
        self.initial = fc.capital_at(self.book, self.rate, self.t0 - timedelta(microseconds=1))

    def rub(self, v: float, ccy: str, day: date | None = None) -> float:
        return v * self.rate(day or self.end, ccy)


def _rename_trading(text):
    if not isinstance(text, str):
        return text
    return (
        text.replace("Результат по\nфьючерсам", "Результат\nтрейдинга")
        .replace("Результат по фьючерсам", TRADING_RU)
        .replace("с учётом фьючерсов", "с учётом трейдинга")
    )


def _first_empty_check(ws) -> None:
    for row in ws.iter_rows(min_row=1, max_row=1):
        for cell in row:
            cell.value = _rename_trading(cell.value)


# Табличные листы


def sheet_operations(report_data: Data, wb) -> int:
    ws = wb["Операции"]
    query = (
        select(FinOperation)
        .where(FinOperation.at >= report_data.t0, FinOperation.at <= report_data.t1)
        .order_by(FinOperation.at, FinOperation.id)
    )
    ops = report_data.session.scalars(query).unique().all()
    bal = report_data.initial
    data = []
    for i, op in enumerate(ops, start=1):
        ccy = (
            op.wallet.currency
            if op.wallet
            else (op.trading_account.base_currency if op.trading_account else "RUB")
        )
        amount_rub = report_data.rub(op.amount, ccy, op.at.date())
        signed = amount_rub if op.kind == "income" else -amount_rub if op.kind == "expense" else 0.0
        way = (
            op.wallet.name
            if op.wallet
            else (f"Счёт «{op.trading_account.name}»" if op.trading_account else None)
        )
        dest = (
            op.to_wallet.name
            if op.to_wallet
            else (f"Счёт «{op.trading_account.name}»" if op.trading_account and op.wallet else None)
        )
        link = op.holding.name if op.holding else None
        flow = {"in": "Поступление", "out": "Списание"}.get(op.flow or "")
        data.append(
            [
                i,
                op.at,
                WEEKDAYS[op.at.weekday()],
                OP_RU[op.kind],
                op.category.name if op.category else None,
                op.description,
                amount_rub,
                signed,
                bal,
                bal + signed,
                way,
                op.comment,
                ccy,
                op.amount,
                report_data.rate(op.at.date(), ccy),
                dest,
                op.to_amount,
                flow,
                link,
                op.quantity,
            ]
        )
        bal += signed
    extra = [
        "Валюта",
        "Сумма в валюте\nкошелька",
        "Курс ЦБ,\n₽",
        "Куда (перевод)",
        "Зачислено",
        "Движение",
        "Позиция",
        "Количество",
    ]
    fill_table(
        _Rep,
        ws,
        data,
        12,
        extra,
        [None, ex.NUM, "0.0000", None, ex.NUM, None, None, ex.NUM],
        [8, 14, 10, 22, 12, 12, 22, 11],
    )
    # Подсказки ввода: актуальные типы, категории и кошельки
    ws.data_validations.dataValidation = []
    lists = {
        "D": list(OP_RU.values()),
        "E": [
            c.name
            for c in report_data.session.scalars(
                select(FinCategory).order_by(FinCategory.kind, FinCategory.position)
            )
        ],
        "K": [
            w.name for w in report_data.session.scalars(select(Wallet).order_by(Wallet.position))
        ],
    }
    for col, items in lists.items():
        text = ",".join(dict.fromkeys(x.replace(",", " ") for x in items))
        if items and len(text) < 250:
            validation = DataValidation(type="list", formula1=f'"{text}"', allow_blank=True)
            validation.add(f"{col}2:{col}{max(len(data) + 200, 800)}")
            ws.add_data_validation(validation)
    return len(data)


def _goal_cols(p: dict) -> list:
    return [
        p.get("goal"),
        p.get("goal_capital"),
        p.get("goal_progress_book"),
        ex.GOAL_RU.get(p.get("goal_status_book")),
    ]


def sheet_week(report_data: Data, wb) -> int:
    ws = wb["Неделя"]
    _first_empty_check(ws)
    rows = report_data.tables["week"]
    data = [
        [
            i,
            p["label"],
            p["start"],
            p["end"],
            p["income_total"],
            p["expense_total"],
            p["trading"],
            p["result"],
            p["start_capital"],
            p["end_capital"],
            p["return"],
            *_goal_cols(p),
            p["other_change"],
            p["savings_rate"],
            "Да" if p["goal_custom"] else None,
        ]
        for i, p in enumerate(rows, start=1)
    ]
    fill_table(
        _Rep,
        ws,
        data,
        15,
        ["Прочее изменение\nкапитала, ₽", "Норма\nсбережений, %", "Своя цель\nпериода"],
        [RUB, ex.PCT, None],
        [15, 12, 10],
    )
    return len(data)


def _extra_cats(data: Data) -> tuple[list[str], list[str], list[str]]:
    inc = [c for c in fc.iter_categories(data.tables["year"], "income") if c not in TEMPLATE_INCOME]
    exp = list(fc.iter_categories(data.tables["year"], "expense"))
    trd = list(fc.iter_categories(data.tables["year"], "trading_by"))
    return inc, exp, trd


def sheet_big_period(report_data: Data, wb, kind: str, title: str) -> int:
    ws = wb[title]
    _first_empty_check(ws)
    inc, exp, trd = _extra_cats(report_data)
    data = []
    for i, period in enumerate(report_data.tables[kind], start=1):
        label = period["start"].year if kind == "year" else period["label"]
        data.append(
            [
                i,
                label,
                period["start"],
                period["end"],
                *[period["income"].get(c, 0.0) for c in TEMPLATE_INCOME],
                period["income_total"],
                period["expense_total"],
                period["trading"],
                period["result"],
                period["start_capital"],
                period["end_capital"],
                period["return"],
                period["savings_rate"],
                *_goal_cols(period),
                period["other_change"],
                *[period["income"].get(c, 0.0) for c in inc],
                *[period["expense"].get(c, 0.0) for c in exp],
                *[period["trading_by"].get(c, 0.0) for c in trd],
            ]
        )
    titles = (
        ["Прочее изменение\nкапитала, ₽"]
        + [f"Доход:\n{c}, ₽" for c in inc]
        + [f"Расход:\n{c}, ₽" for c in exp]
        + [f"Трейдинг:\n{c}, ₽" for c in trd]
    )
    fill_table(_Rep, ws, data, 20, titles, [RUB] * len(titles), [15] * len(titles))
    return len(data)


def make_month_sheet(wb) -> None:
    """Лист «Месяц» по образцу «Квартал» (в книге его не было, в приложении есть месячные цели)."""
    src = wb["Квартал"]
    ws = wb.copy_worksheet(src)
    ws.title = "Месяц"
    wb.move_sheet(ws, offset=wb.sheetnames.index("Квартал") - wb.sheetnames.index("Месяц"))
    for cell in ws[1]:
        if isinstance(cell.value, str):
            cell.value = (
                cell.value.replace("квартала", "месяца")
                .replace("квартал", "месяц")
                .replace("Квартал", "Месяц")
                .replace("кв.", "мес.")
            )
    ws.freeze_panes = src.freeze_panes
    for k, dim in src.column_dimensions.items():
        ws.column_dimensions[k].width = dim.width


# Дашборд и цели


def sheet_dashboard(data: Data, wb, n_weeks: int, n_quarters: int) -> None:
    ws = wb["Дашборд"]
    summary = data.summary
    ws["A2"] = (
        f"Отчёт о финансах с {data.start:%d.%m.%Y} по {data.end:%d.%m.%Y} · расчёт в рублях по курсу ЦБ · "
        f"трейдинг — по журналу сделок · сформирован {datetime.now():%d.%m.%Y %H:%M}"
    )
    ws["A5"] = "Капитал на начало периода, ₽"
    ws["B5"] = data.initial
    ws["B8"] = data.parts.total_rub
    ws["B9"] = summary["income_total"]
    ws["B10"] = summary["expense_total"]
    ws["A11"] = f"{TRADING_RU} (всего), ₽"
    ws["B11"] = summary["trading"]
    ws["B12"] = summary["net_savings"]
    ws["B13"] = summary["savings_rate"]
    head = [Style.of(ws.cell(row=15, column=j)) for j in (1, 2)]
    lab = [Style.of(ws.cell(row=16, column=j)) for j in (1, 2)]
    for merged in [m for m in ws.merged_cells.ranges if m.min_row >= 15]:
        ws.unmerge_cells(str(merged))
    for row in range(15, ws.max_row + 1):
        for j in (1, 2):
            ws.cell(row=row, column=j).value = None
            ws.cell(row=row, column=j).style = "Normal"

    def block(start: int, title: str, items: list[tuple[str, float]]) -> tuple[int, int]:
        ws.cell(row=start, column=1, value=title)
        for j in (1, 2):
            head[j - 1].apply(ws.cell(row=start, column=j))
        ws.merge_cells(start_row=start, start_column=1, end_row=start, end_column=2)
        for i, (name, v) in enumerate(items, start=start + 1):
            lab[0].apply(ws.cell(row=i, column=1, value=f"{name}, ₽"))
            lab[1].apply(ws.cell(row=i, column=2, value=v))
        return start + 1, start + max(len(items), 1)

    inc = sorted(
        set(TEMPLATE_INCOME) | set(summary["income"]),
        key=lambda c: (
            c not in TEMPLATE_INCOME,
            TEMPLATE_INCOME.index(c) if c in TEMPLATE_INCOME else 0,
            -summary["income"].get(c, 0),
        ),
    )
    exp_names = [
        c.name
        for c in data.session.scalars(
            select(FinCategory)
            .where(FinCategory.kind == "expense", FinCategory.archived.is_(False))
            .order_by(FinCategory.position)
        )
    ]
    exp = list(
        dict.fromkeys(exp_names + sorted(summary["expense"], key=lambda c: -summary["expense"][c]))
    )
    i0, i1 = block(15, "ДОХОДЫ ПО ИСТОЧНИКАМ", [(c, summary["income"].get(c, 0.0)) for c in inc])
    e0, e1 = block(
        i1 + 2, "РАСХОДЫ ПО КАТЕГОРИЯМ", [(c, summary["expense"].get(c, 0.0)) for c in exp]
    )
    # Дополнительные блоки: состав капитала, валюты, трейдинг по счетам
    parts = data.parts
    names = {
        "w": {w.id: w.name for w in data.book.wallets},
        "t": {t.id: t.name for t in data.book.trading},
        "h": {h.id: h.name for h in data.book.holdings},
    }
    ccy = {
        "w": {w.id: w.currency for w in data.book.wallets},
        "t": {t.id: t.currency for t in data.book.trading},
        "h": {h.id: h.currency for h in data.book.holdings},
    }
    rub = lambda k, i, v: data.rub(v, ccy[k][i])  # noqa: E731
    comp = (
        [(f"Кошелёк «{names['w'][i]}», ₽", rub("w", i, v), RUB) for i, v in parts.wallets.items()]
        + [
            (f"Торговый счёт «{names['t'][i]}», ₽", rub("t", i, v), RUB)
            for i, v in parts.trading.items()
        ]
        + [
            (f"Инвестиции: {names['h'][i]}, ₽", rub("h", i, v), RUB)
            for i, v in parts.investments.items()
        ]
        + [("Итого капитал, ₽", parts.total_rub, RUB)]
    )
    row = _extra_block(_Rep, ws, e1 + 2, "СОСТАВ КАПИТАЛА", comp, 15, 16)
    usd = data.rate(data.end, "USD")
    cur = [(f"В {c}", v, ex.money_fmt(c)) for c, v in sorted(parts.by_currency.items())]
    cur += [
        ("Курс USD/RUB (ЦБ), ₽", usd, "0.0000"),
        ("Капитал в $", parts.total_rub / usd if usd else None, ex.money_fmt("USD")),
    ]
    row = _extra_block(_Rep, ws, row, "КАПИТАЛ ПО ВАЛЮТАМ", cur, 15, 16)
    trd = [
        (f"{n}, ₽", v, RUB)
        for n, v in sorted(summary["trading_by"].items(), key=lambda x: -abs(x[1]))
    ] or [("Нет сделок", None, None)]
    _extra_block(_Rep, ws, row, "ТРЕЙДИНГ ПО СЧЕТАМ (ЗА ПЕРИОД)", trd, 15, 16)

    for chart in ws._charts:
        t = _chart_title(chart) or ""
        if t.startswith("Капитал"):
            _set_title(chart, _rename_trading(t))
            _set_ref(
                chart.series[0], f"Неделя!$J$2:$J${n_weeks + 1}", f"Неделя!$A$2:$A${n_weeks + 1}"
            )
        elif t.startswith("Доходы по"):
            _set_ref(chart.series[0], f"Дашборд!$B${i0}:$B${i1}", f"Дашборд!$A${i0}:$A${i1}")
        elif t.startswith("Расходы по"):
            _set_ref(chart.series[0], f"Дашборд!$B${e0}:$B${e1}", f"Дашборд!$A${e0}:$A${e1}")
        elif t.startswith("Доходы vs"):
            for s_, col in zip(chart.series, ("I", "J")):
                _set_ref(
                    s_,
                    f"Квартал!${col}$2:${col}${n_quarters + 1}",
                    f"Квартал!$B$2:$B${n_quarters + 1}",
                )


def sheet_goals(data: Data, wb, n_weeks: int) -> None:
    ws = wb["Цели"]
    ws["B5"], ws["B6"] = data.defaults["week"], data.defaults["week"] * 13
    ws["B7"], ws["B8"] = data.defaults["quarter"], data.defaults["quarter"] * 4
    ws["B9"] = data.defaults["year"]

    def last(kind: str) -> dict | None:
        rows = data.tables[kind]
        return rows[-1] if rows else None

    y = last("year")
    if y:
        prog = y.get("goal_progress_book") or 0.0
        ws["B13"] = y["start"].year
        ws["B14"], ws["B15"], ws["B16"] = (
            y["start_capital"],
            y.get("goal_capital"),
            y["end_capital"],
        )
        ws["B17"] = max((y.get("goal_capital") or 0) - y["end_capital"], 0)
        ws["B18"], ws["B19"] = prog, ex.GOAL_RU.get(y.get("goal_status_book"), "—")
        ws["O13"], ws["O14"] = min(prog, 1), max(1 - prog, 0)
    quarter = last("quarter")
    if quarter:
        ws["B22"], ws["B23"], ws["B24"] = (
            quarter["label"],
            quarter["start_capital"],
            quarter.get("goal_capital"),
        )
        ws["B25"], ws["B26"], ws["B27"] = (
            quarter["end_capital"],
            quarter.get("goal_progress_book"),
            ex.GOAL_RU.get(quarter.get("goal_status_book"), "—"),
        )
    w = last("week")
    if w:
        ws["B30"], ws["B31"], ws["B32"] = w["label"], w["result"], w.get("goal")
        ws["B33"], ws["B34"] = (
            w.get("goal_progress_book"),
            ex.GOAL_RU.get(w.get("goal_status_book"), "—"),
        )
    weeks = data.tables["week"]
    ws["B37"] = (
        (sum(1 for x in weeks if x.get("goal_status_book") == calc.GOAL_ABOVE) / len(weeks))
        if weeks
        else 0
    )
    ws["B38"] = (sum(x["result"] for x in weeks) / len(weeks)) if weeks else 0
    month = last("month")
    if month:
        _extra_block(
            _Rep,
            ws,
            40,
            "МЕСЯЧНАЯ ЦЕЛЬ — ТЕКУЩИЙ МЕСЯЦ",
            [
                ("Целевые сбережения в месяц (по умолчанию), ₽", data.defaults["month"], RUB),
                ("Месяц", month["label"], None),
                ("Капитал на начало месяца, ₽", month["start_capital"], RUB),
                ("Целевой капитал на конец месяца, ₽", month.get("goal_capital"), RUB),
                ("Факт. капитал сейчас, ₽", month["end_capital"], RUB),
                ("Выполнение месячной цели, %", month.get("goal_progress_book"), ex.PCT),
                ("Статус", ex.GOAL_RU.get(month.get("goal_status_book"), "—"), None),
            ],
            21,
            23,
        )
    for chart in ws._charts:
        title = _chart_title(chart) or ""
        if title.startswith("Факт vs"):
            for s_, col in zip(chart.series, ("J", "M")):
                _set_ref(
                    s_, f"Неделя!${col}$2:${col}${n_weeks + 1}", f"Неделя!$A$2:$A${n_weeks + 1}"
                )
        elif title.startswith("Выполнение"):
            _set_ref(
                chart.series[0], f"Неделя!$N$2:$N${n_weeks + 1}", f"Неделя!$A$2:$A${n_weeks + 1}"
            )


# Дополнительные листы


def _table(
    wb,
    title: str,
    titles: list[str],
    data: list[list],
    fmts: list[str | None],
    widths: list[float] | None = None,
):
    ws = wb.create_sheet(title)
    ex.write_table(ws, titles, data, fmts, widths=widths)
    return ws


def sheet_wallets(report_data: Data, wb) -> None:
    data = []
    for wallet in report_data.session.scalars(
        select(Wallet).order_by(Wallet.archived, Wallet.position, Wallet.id)
    ):
        wallet_in = report_data.book.wallet_by_id[wallet.id]
        b0 = fc.wallet_balance(
            report_data.book, wallet_in, report_data.t0 - timedelta(microseconds=1)
        )
        b1 = fc.wallet_balance(report_data.book, wallet_in, report_data.t1)
        data.append(
            [
                wallet.name,
                fin.WALLET_KINDS.get(wallet.kind, wallet.kind),
                wallet.currency,
                wallet.opened_at,
                wallet.initial_balance,
                b0,
                b1,
                report_data.rub(b1, wallet.currency),
                "Да" if wallet.in_capital else "Нет",
                "Да" if wallet.archived else "Нет",
                wallet.comment,
            ]
        )
    _table(
        wb,
        "Кошельки",
        [
            "Кошелёк",
            "Вид",
            "Валюта",
            "Открыт",
            "Начальный\nостаток",
            "Остаток на\nначало периода",
            "Остаток на\nконец периода",
            "Остаток, ₽",
            "В капитале",
            "Архив",
            "Комментарий",
        ],
        data,
        [None, None, None, ex.DATE, ex.NUM, ex.NUM, ex.NUM, RUB, None, None, None],
        [22, 16, 9, 11, 13, 15, 15, 14, 11, 8, 30],
    )


def sheet_trading(report_data: Data, wb) -> None:
    data = []
    for account in report_data.session.scalars(
        select(Account).order_by(Account.archived, Account.position, Account.id)
    ):
        trading = report_data.book.trading_by_id[account.id]
        b0 = fc.trading_balance(trading, report_data.t0 - timedelta(microseconds=1))
        b1 = fc.trading_balance(trading, report_data.t1)
        pnl = sum(v for at, v in trading.pnl if report_data.t0 <= at <= report_data.t1)
        flows = [v for at, v in trading.flows if report_data.t0 <= at <= report_data.t1]
        n = sum(1 for at, _ in trading.pnl if report_data.t0 <= at <= report_data.t1)
        data.append(
            [
                account.name,
                account.base_currency,
                "Да" if account.in_capital else "Нет",
                b0,
                n,
                pnl,
                sum(x for x in flows if x > 0),
                -sum(x for x in flows if x < 0),
                b1,
                report_data.rub(b1, account.base_currency),
                sum(
                    v * report_data.rate(at.date(), account.base_currency)
                    for at, v in trading.pnl
                    if report_data.t0 <= at <= report_data.t1
                ),
            ]
        )
    _table(
        wb,
        "Трейдинг",
        [
            "Торговый счёт",
            "Валюта",
            "В капитале",
            "Баланс на\nначало периода",
            "Сделок",
            "Результат\nсделок",
            "Пополнения",
            "Выводы и\nвыплаты",
            "Баланс на\nконец периода",
            "Баланс, ₽",
            "Результат, ₽",
        ],
        data,
        [None, None, None, ex.NUM, "0", ex.NUM, ex.NUM, ex.NUM, ex.NUM, RUB, RUB],
        [24, 9, 11, 15, 9, 13, 13, 13, 15, 14, 14],
    )


def sheet_budgets(report_data: Data, wb) -> None:
    data = []
    near = float(fin.settings_svc.get_all(report_data.session)["fin_budget_near"])
    month = date(report_data.start.year, report_data.start.month, 1)
    while month <= report_data.end:
        for b in fc.budget_status(
            report_data.book,
            report_data.rate,
            month,
            fin.budgets_for(report_data.session, month),
            near,
        ):
            if b["budget"] is None and not b["spent"]:
                continue
            status_names = {
                "ok": "✅ В норме",
                "near": "⚠ Близко к лимиту",
                "over": "⛔ Превышен",
            }.get(b["status"], "Без бюджета")
            data.append(
                [
                    calc.period_label("month", month),
                    b["category"],
                    b["budget"],
                    b["spent"],
                    b["remaining"],
                    b["used"],
                    status_names,
                ]
            )
        month = calc.next_period_start("month", month)
    ws = _table(
        wb,
        "Бюджеты",
        [
            "Месяц",
            "Категория",
            "Бюджет, ₽",
            "Потрачено, ₽",
            "Остаток, ₽",
            "Использовано, %",
            "Статус",
        ],
        data,
        [None, None, RUB, RUB, RUB, ex.PCT, None],
        [16, 26, 13, 13, 13, 13, 18],
    )
    if data:
        ex.status_colors(ws, f"G2:G{len(data) + 1}")


def sheet_recurring(report_data: Data, wb) -> None:
    units = {"day": "дн.", "week": "нед.", "month": "мес.", "year": "г."}
    data = []
    for recurring in report_data.session.scalars(
        select(FinRecurring).order_by(FinRecurring.active.desc(), FinRecurring.next_date)
    ):
        wallet = (
            report_data.session.get(Wallet, recurring.wallet_id) if recurring.wallet_id else None
        )
        category = (
            report_data.session.get(FinCategory, recurring.category_id)
            if recurring.category_id
            else None
        )
        data.append(
            [
                recurring.name,
                OP_RU.get(recurring.kind),
                recurring.amount,
                wallet.currency if wallet else "RUB",
                f"каждые {recurring.every} {units[recurring.unit]}",
                recurring.next_date,
                recurring.end_date,
                wallet.name if wallet else None,
                category.name if category else None,
                fc.monthly_equivalent(recurring.amount, recurring.every, recurring.unit),
                "Да" if recurring.auto_create else "Нет",
                "Да" if recurring.active else "Нет",
                recurring.comment,
            ]
        )
    _table(
        wb,
        "Регулярные платежи",
        [
            "Название",
            "Тип",
            "Сумма",
            "Валюта",
            "Периодичность",
            "Следующая\nдата",
            "До",
            "Кошелёк",
            "Категория",
            "В месяц",
            "Автосоздание",
            "Активен",
            "Комментарий",
        ],
        data,
        [None, None, ex.NUM, None, None, ex.DATE, ex.DATE, None, None, ex.NUM, None, None, None],
        [24, 10, 12, 8, 16, 12, 11, 16, 22, 12, 12, 9, 28],
    )


def sheet_holdings(report_data: Data, wb) -> None:
    kinds = {
        "stock": "Акция",
        "bond": "Облигация",
        "fund": "Фонд",
        "crypto": "Крипта",
        "deposit": "Вклад",
        "other": "Другое",
    }
    data = []
    for holding in report_data.session.scalars(
        select(FinHolding).order_by(FinHolding.archived, FinHolding.id)
    ):
        position = fc.position(
            report_data.book, report_data.book.holding_by_id[holding.id], report_data.t1
        )
        data.append(
            [
                holding.name,
                holding.instrument.symbol if holding.instrument else None,
                kinds.get(holding.kind, holding.kind),
                holding.currency,
                position.quantity,
                position.avg_price,
                holding.price,
                holding.price_at,
                position.cost,
                position.value,
                report_data.rub(position.value, holding.currency),
                position.unrealized,
                position.unrealized / position.cost if position.cost else None,
                position.realized,
                position.income,
                position.unrealized + position.realized + position.income,
            ]
        )
    _table(
        wb,
        "Инвестиции",
        [
            "Позиция",
            "Тикер",
            "Вид",
            "Валюта",
            "Количество",
            "Средняя\nцена",
            "Текущая\nцена",
            "Цена на",
            "Стоимость\nпокупки",
            "Оценка",
            "Оценка, ₽",
            "Нереализ.\nрезультат",
            "Нереализ.,\n%",
            "Реализ.\nрезультат",
            "Дивиденды\nи купоны",
            "Итого\nрезультат",
        ],
        data,
        [
            None,
            None,
            None,
            None,
            ex.NUM,
            ex.NUM,
            ex.NUM,
            ex.DATETIME,
            ex.NUM,
            ex.NUM,
            RUB,
            ex.NUM,
            ex.PCT,
            ex.NUM,
            ex.NUM,
            ex.NUM,
        ],
        [22, 10, 10, 8, 11, 11, 11, 15, 13, 13, 14, 13, 11, 12, 12, 12],
    )


# Сборка


def build(
    session: Session, f_from: date | None = None, f_to: date | None = None
) -> tuple[bytes, tuple[date, date]]:
    fin.process_due(session)
    data = Data(session, f_from, f_to)
    wb = openpyxl.load_workbook(TEMPLATE)
    for name in ("Инструкция", "Фьючерсы"):
        if name in wb.sheetnames:
            wb.remove(wb[name])
    make_month_sheet(wb)
    sheet_operations(data, wb)
    n_weeks = sheet_week(data, wb)
    sheet_big_period(data, wb, "month", "Месяц")
    n_quarters = sheet_big_period(data, wb, "quarter", "Квартал")
    sheet_big_period(data, wb, "year", "Год")
    sheet_dashboard(data, wb, n_weeks, n_quarters)
    sheet_goals(data, wb, n_weeks)
    sheet_wallets(data, wb)
    sheet_trading(data, wb)
    sheet_budgets(data, wb)
    sheet_recurring(data, wb)
    sheet_holdings(data, wb)
    for ws in wb.worksheets:
        for row in ws.iter_rows(max_row=min(ws.max_row, 60)):
            for cell in row:
                if isinstance(cell.value, str) and "фьючерс" in cell.value.lower():
                    cell.value = _rename_trading(cell.value)
        ws.sheet_view.tabSelected = False
    wb.active = 0
    wb.properties.title = f"Отчёт о финансах с {data.start:%d.%m.%Y} по {data.end:%d.%m.%Y}"
    wb.calculation.fullCalcOnLoad = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), (data.start, data.end)
