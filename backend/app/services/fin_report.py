"""Отчёт Excel по личным финансам «1 в 1» как книга «Личные финансы» (assets/finance_template.xlsx).

Листы шаблона (Дашборд, Цели, Операции, Неделя, Квартал, Год) заполняются готовыми значениями приложения;
добавлены лист «Месяц» и листы кошельков, капитала, трейдинга, бюджетов, регулярных платежей, долгов, инвестиций.
Лист «Фьючерсы» исходной книги не используется: трейдинг — результат журнала сделок по торговым счетам.
"""
from __future__ import annotations

import io
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, fincalc as fc
from ..models import Account, FinCategory, FinDebt, FinHolding, FinOperation, FinRecurring, Wallet
from . import export as ex
from . import finance as fin
from .report import Style, _chart_title, _extra_block, _set_ref, _set_title, fill_table

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "finance_template.xlsx"
RUB = '#,##0 "₽";[Red]-#,##0 "₽"'
RUB2 = '#,##0.00 "₽";[Red]-#,##0.00 "₽"'
OP_RU = {"income": "Доход", "expense": "Расход", "transfer": "Перевод", "debt": "Долг", "invest": "Инвестиция"}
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
            rows = fc.period_table(self.book, self.rate, kind, self.defaults[kind], fin.period_goals(session, kind),
                                   until=self.end)
            self.tables[kind] = [r for r in rows if r["end"] >= self.start]
        self.summary = fc.summary(self.book, self.rate, self.t0, self.t1)
        live = self.end >= date.today()
        self.parts = fc.capital_parts(self.book, self.rate, None if live else self.t1, market=live)
        self.initial = fc.capital_at(self.book, self.rate, self.t0 - timedelta(microseconds=1))

    def rub(self, v: float, ccy: str, d: date | None = None) -> float:
        return v * self.rate(d or self.end, ccy)


def _rename_trading(text):
    if not isinstance(text, str):
        return text
    return (text.replace("Результат по\nфьючерсам", "Результат\nтрейдинга").replace("Результат по фьючерсам", TRADING_RU)
            .replace("с учётом фьючерсов", "с учётом трейдинга"))


def _first_empty_check(ws) -> None:
    for row in ws.iter_rows(min_row=1, max_row=1):
        for c in row:
            c.value = _rename_trading(c.value)


# --- Табличные листы ---------------------------------------------------------------------------------------


def sheet_operations(d: Data, wb) -> int:
    ws = wb["Операции"]
    q = (select(FinOperation).where(FinOperation.at >= d.t0, FinOperation.at <= d.t1)
         .order_by(FinOperation.at, FinOperation.id))
    ops = d.session.scalars(q).unique().all()
    bal = d.initial
    data = []
    for i, o in enumerate(ops, start=1):
        ccy = o.wallet.currency if o.wallet else (o.trading_account.base_currency if o.trading_account else "RUB")
        amount_rub = d.rub(o.amount, ccy, o.at.date())
        signed = amount_rub if o.kind == "income" else -amount_rub if o.kind == "expense" else 0.0
        way = o.wallet.name if o.wallet else (f"Счёт «{o.trading_account.name}»" if o.trading_account else None)
        dest = o.to_wallet.name if o.to_wallet else (
            f"Счёт «{o.trading_account.name}»" if o.trading_account and o.wallet else None)
        link = o.debt.name if o.debt else o.holding.name if o.holding else None
        flow = {"in": "Поступление", "out": "Списание"}.get(o.flow or "")
        data.append([i, o.at, WEEKDAYS[o.at.weekday()], OP_RU[o.kind], o.category.name if o.category else None,
                     o.description, amount_rub, signed, bal, bal + signed, way, o.comment,
                     ccy, o.amount, d.rate(o.at.date(), ccy), dest, o.to_amount, flow, link, o.quantity])
        bal += signed
    extra = ["Валюта", "Сумма в валюте\nкошелька", "Курс ЦБ,\n₽", "Куда (перевод)", "Зачислено", "Движение",
             "Долг / позиция", "Количество"]
    fill_table(_Rep, ws, data, 12, extra, [None, ex.NUM, "0.0000", None, ex.NUM, None, None, ex.NUM],
               [8, 14, 10, 22, 12, 12, 22, 11])
    # Подсказки ввода: актуальные типы, категории и кошельки
    ws.data_validations.dataValidation = []
    lists = {"D": list(OP_RU.values()),
             "E": [c.name for c in d.session.scalars(select(FinCategory).order_by(FinCategory.kind, FinCategory.position))],
             "K": [w.name for w in d.session.scalars(select(Wallet).order_by(Wallet.position))]}
    for col, items in lists.items():
        text = ",".join(dict.fromkeys(x.replace(",", " ") for x in items))
        if items and len(text) < 250:
            dv = DataValidation(type="list", formula1=f'"{text}"', allow_blank=True)
            dv.add(f"{col}2:{col}{max(len(data) + 200, 800)}")
            ws.add_data_validation(dv)
    return len(data)


def _goal_cols(p: dict) -> list:
    return [p.get("goal"), p.get("goal_capital"), p.get("goal_progress_book"), ex.GOAL_RU.get(p.get("goal_status_book"))]


def sheet_week(d: Data, wb) -> int:
    ws = wb["Неделя"]
    _first_empty_check(ws)
    rows = d.tables["week"]
    data = [[i, p["label"], p["start"], p["end"], p["income_total"], p["expense_total"], p["trading"], p["result"],
             p["start_capital"], p["end_capital"], p["return"], *_goal_cols(p), p["other_change"], p["savings_rate"],
             "Да" if p["goal_custom"] else None] for i, p in enumerate(rows, start=1)]
    fill_table(_Rep, ws, data, 15, ["Прочее изменение\nкапитала, ₽", "Норма\nсбережений, %", "Своя цель\nпериода"],
               [RUB, ex.PCT, None], [15, 12, 10])
    return len(data)


def _extra_cats(d: Data) -> tuple[list[str], list[str], list[str]]:
    inc = [c for c in fc.iter_categories(d.tables["year"], "income") if c not in TEMPLATE_INCOME]
    exp = list(fc.iter_categories(d.tables["year"], "expense"))
    trd = list(fc.iter_categories(d.tables["year"], "trading_by"))
    return inc, exp, trd


def sheet_big_period(d: Data, wb, kind: str, title: str) -> int:
    ws = wb[title]
    _first_empty_check(ws)
    inc, exp, trd = _extra_cats(d)
    data = []
    for i, p in enumerate(d.tables[kind], start=1):
        label = p["start"].year if kind == "year" else p["label"]
        data.append([i, label, p["start"], p["end"], *[p["income"].get(c, 0.0) for c in TEMPLATE_INCOME],
                     p["income_total"], p["expense_total"], p["trading"], p["result"], p["start_capital"],
                     p["end_capital"], p["return"], p["savings_rate"], *_goal_cols(p), p["other_change"],
                     *[p["income"].get(c, 0.0) for c in inc], *[p["expense"].get(c, 0.0) for c in exp],
                     *[p["trading_by"].get(c, 0.0) for c in trd]])
    titles = (["Прочее изменение\nкапитала, ₽"] + [f"Доход:\n{c}, ₽" for c in inc] + [f"Расход:\n{c}, ₽" for c in exp]
              + [f"Трейдинг:\n{c}, ₽" for c in trd])
    fill_table(_Rep, ws, data, 20, titles, [RUB] * len(titles), [15] * len(titles))
    return len(data)


def make_month_sheet(wb) -> None:
    """Лист «Месяц» по образцу «Квартал» (в книге его не было, в приложении есть месячные цели)."""
    src = wb["Квартал"]
    ws = wb.copy_worksheet(src)
    ws.title = "Месяц"
    wb.move_sheet(ws, offset=wb.sheetnames.index("Квартал") - wb.sheetnames.index("Месяц"))
    for c in ws[1]:
        if isinstance(c.value, str):
            c.value = c.value.replace("квартала", "месяца").replace("квартал", "месяц").replace("Квартал", "Месяц")\
                .replace("кв.", "мес.")
    ws.freeze_panes = src.freeze_panes
    for k, dim in src.column_dimensions.items():
        ws.column_dimensions[k].width = dim.width


# --- Дашборд и цели ------------------------------------------------------------------------------------------


def sheet_dashboard(d: Data, wb, n_weeks: int, n_quarters: int) -> None:
    ws = wb["Дашборд"]
    s = d.summary
    ws["A2"] = (f"Отчёт о финансах с {d.start:%d.%m.%Y} по {d.end:%d.%m.%Y} · расчёт в рублях по курсу ЦБ · "
                f"трейдинг — по журналу сделок · сформирован {datetime.now():%d.%m.%Y %H:%M}")
    ws["A5"] = "Капитал на начало периода, ₽"
    ws["B5"] = d.initial
    ws["B8"] = d.parts.total_rub
    ws["B9"] = s["income_total"]
    ws["B10"] = s["expense_total"]
    ws["A11"] = f"{TRADING_RU} (всего), ₽"
    ws["B11"] = s["trading"]
    ws["B12"] = s["net_savings"]
    ws["B13"] = s["savings_rate"]
    head = [Style.of(ws.cell(row=15, column=j)) for j in (1, 2)]
    lab = [Style.of(ws.cell(row=16, column=j)) for j in (1, 2)]
    for mr in [m for m in ws.merged_cells.ranges if m.min_row >= 15]:
        ws.unmerge_cells(str(mr))
    for r in range(15, ws.max_row + 1):
        for j in (1, 2):
            ws.cell(row=r, column=j).value = None
            ws.cell(row=r, column=j).style = "Normal"

    def block(start: int, title: str, items: list[tuple[str, float]]) -> tuple[int, int]:
        ws.cell(row=start, column=1, value=title)
        for j in (1, 2):
            head[j - 1].apply(ws.cell(row=start, column=j))
        ws.merge_cells(start_row=start, start_column=1, end_row=start, end_column=2)
        for i, (name, v) in enumerate(items, start=start + 1):
            lab[0].apply(ws.cell(row=i, column=1, value=f"{name}, ₽"))
            lab[1].apply(ws.cell(row=i, column=2, value=v))
        return start + 1, start + max(len(items), 1)

    inc = sorted(set(TEMPLATE_INCOME) | set(s["income"]), key=lambda c: (c not in TEMPLATE_INCOME,
                                                                         TEMPLATE_INCOME.index(c) if c in TEMPLATE_INCOME else 0, -s["income"].get(c, 0)))
    exp_names = [c.name for c in d.session.scalars(select(FinCategory).where(FinCategory.kind == "expense",
                                                                           FinCategory.archived.is_(False))
                                                  .order_by(FinCategory.position))]
    exp = list(dict.fromkeys(exp_names + sorted(s["expense"], key=lambda c: -s["expense"][c])))
    i0, i1 = block(15, "ДОХОДЫ ПО ИСТОЧНИКАМ", [(c, s["income"].get(c, 0.0)) for c in inc])
    e0, e1 = block(i1 + 2, "РАСХОДЫ ПО КАТЕГОРИЯМ", [(c, s["expense"].get(c, 0.0)) for c in exp])
    # Дополнительные блоки: состав капитала, валюты, трейдинг по счетам
    p = d.parts
    names = {"w": {w.id: w.name for w in d.book.wallets}, "t": {t.id: t.name for t in d.book.trading},
             "h": {h.id: h.name for h in d.book.holdings}, "d": {x.id: x.name for x in d.book.debts}}
    ccy = {"w": {w.id: w.currency for w in d.book.wallets}, "t": {t.id: t.currency for t in d.book.trading},
           "h": {h.id: h.currency for h in d.book.holdings}, "d": {x.id: x.currency for x in d.book.debts}}
    rub = lambda k, i, v: d.rub(v, ccy[k][i])  # noqa: E731
    comp = ([(f"Кошелёк «{names['w'][i]}», ₽", rub("w", i, v), RUB) for i, v in p.wallets.items()]
            + [(f"Торговый счёт «{names['t'][i]}», ₽", rub("t", i, v), RUB) for i, v in p.trading.items()]
            + [(f"Инвестиции: {names['h'][i]}, ₽", rub("h", i, v), RUB) for i, v in p.investments.items()]
            + [(f"Мне должны: {names['d'][i]}, ₽", rub("d", i, v), RUB) for i, v in p.receivables.items()]
            + [(f"Я должен: {names['d'][i]}, ₽", -rub("d", i, v), RUB) for i, v in p.liabilities.items()]
            + [("Итого капитал, ₽", p.total_rub, RUB)])
    r = _extra_block(_Rep, ws, e1 + 2, "СОСТАВ КАПИТАЛА", comp, 15, 16)
    usd = d.rate(d.end, "USD")
    cur = [(f"В {c}", v, ex.money_fmt(c)) for c, v in sorted(p.by_currency.items())]
    cur += [("Курс USD/RUB (ЦБ), ₽", usd, "0.0000"), ("Капитал в $", p.total_rub / usd if usd else None, ex.money_fmt("USD"))]
    r = _extra_block(_Rep, ws, r, "КАПИТАЛ ПО ВАЛЮТАМ", cur, 15, 16)
    trd = [(f"{n}, ₽", v, RUB) for n, v in sorted(s["trading_by"].items(), key=lambda x: -abs(x[1]))] or [("Нет сделок", None, None)]
    _extra_block(_Rep, ws, r, "ТРЕЙДИНГ ПО СЧЕТАМ (ЗА ПЕРИОД)", trd, 15, 16)

    for ch in ws._charts:
        t = _chart_title(ch) or ""
        if t.startswith("Капитал"):
            _set_title(ch, _rename_trading(t))
            _set_ref(ch.series[0], f"Неделя!$J$2:$J${n_weeks + 1}", f"Неделя!$A$2:$A${n_weeks + 1}")
        elif t.startswith("Доходы по"):
            _set_ref(ch.series[0], f"Дашборд!$B${i0}:$B${i1}", f"Дашборд!$A${i0}:$A${i1}")
        elif t.startswith("Расходы по"):
            _set_ref(ch.series[0], f"Дашборд!$B${e0}:$B${e1}", f"Дашборд!$A${e0}:$A${e1}")
        elif t.startswith("Доходы vs"):
            for s_, col in zip(ch.series, ("I", "J")):
                _set_ref(s_, f"Квартал!${col}$2:${col}${n_quarters + 1}", f"Квартал!$B$2:$B${n_quarters + 1}")


def sheet_goals(d: Data, wb, n_weeks: int) -> None:
    ws = wb["Цели"]
    ws["B5"], ws["B6"] = d.defaults["week"], d.defaults["week"] * 13
    ws["B7"], ws["B8"] = d.defaults["quarter"], d.defaults["quarter"] * 4
    ws["B9"] = d.defaults["year"]

    def last(kind: str) -> dict | None:
        rows = d.tables[kind]
        return rows[-1] if rows else None

    y = last("year")
    if y:
        prog = y.get("goal_progress_book") or 0.0
        ws["B13"] = y["start"].year
        ws["B14"], ws["B15"], ws["B16"] = y["start_capital"], y.get("goal_capital"), y["end_capital"]
        ws["B17"] = max((y.get("goal_capital") or 0) - y["end_capital"], 0)
        ws["B18"], ws["B19"] = prog, ex.GOAL_RU.get(y.get("goal_status_book"), "—")
        ws["O13"], ws["O14"] = min(prog, 1), max(1 - prog, 0)
    qr = last("quarter")
    if qr:
        ws["B22"], ws["B23"], ws["B24"] = qr["label"], qr["start_capital"], qr.get("goal_capital")
        ws["B25"], ws["B26"], ws["B27"] = qr["end_capital"], qr.get("goal_progress_book"), ex.GOAL_RU.get(qr.get("goal_status_book"), "—")
    w = last("week")
    if w:
        ws["B30"], ws["B31"], ws["B32"] = w["label"], w["result"], w.get("goal")
        ws["B33"], ws["B34"] = w.get("goal_progress_book"), ex.GOAL_RU.get(w.get("goal_status_book"), "—")
    weeks = d.tables["week"]
    ws["B37"] = (sum(1 for x in weeks if x.get("goal_status_book") == calc.GOAL_ABOVE) / len(weeks)) if weeks else 0
    ws["B38"] = (sum(x["result"] for x in weeks) / len(weeks)) if weeks else 0
    m = last("month")
    if m:
        _extra_block(_Rep, ws, 40, "МЕСЯЧНАЯ ЦЕЛЬ — ТЕКУЩИЙ МЕСЯЦ", [
            ("Целевые сбережения в месяц (по умолчанию), ₽", d.defaults["month"], RUB),
            ("Месяц", m["label"], None),
            ("Капитал на начало месяца, ₽", m["start_capital"], RUB),
            ("Целевой капитал на конец месяца, ₽", m.get("goal_capital"), RUB),
            ("Факт. капитал сейчас, ₽", m["end_capital"], RUB),
            ("Выполнение месячной цели, %", m.get("goal_progress_book"), ex.PCT),
            ("Статус", ex.GOAL_RU.get(m.get("goal_status_book"), "—"), None),
        ], 21, 23)
    for ch in ws._charts:
        t = _chart_title(ch) or ""
        if t.startswith("Факт vs"):
            for s_, col in zip(ch.series, ("J", "M")):
                _set_ref(s_, f"Неделя!${col}$2:${col}${n_weeks + 1}", f"Неделя!$A$2:$A${n_weeks + 1}")
        elif t.startswith("Выполнение"):
            _set_ref(ch.series[0], f"Неделя!$N$2:$N${n_weeks + 1}", f"Неделя!$A$2:$A${n_weeks + 1}")


# --- Дополнительные листы --------------------------------------------------------------------------------


def _table(wb, title: str, titles: list[str], data: list[list], fmts: list[str | None], widths: list[float] | None = None):
    ws = wb.create_sheet(title)
    ex.write_table(ws, titles, data, fmts, widths=widths)
    return ws


def sheet_wallets(d: Data, wb) -> None:
    data = []
    for w in d.session.scalars(select(Wallet).order_by(Wallet.archived, Wallet.position, Wallet.id)):
        wi = d.book.wallet_by_id[w.id]
        b0 = fc.wallet_balance(d.book, wi, d.t0 - timedelta(microseconds=1))
        b1 = fc.wallet_balance(d.book, wi, d.t1)
        data.append([w.name, fin.WALLET_KINDS.get(w.kind, w.kind), w.currency, w.opened_at, w.initial_balance, b0, b1,
                     d.rub(b1, w.currency), "Да" if w.in_capital else "Нет", "Да" if w.archived else "Нет", w.comment])
    _table(wb, "Кошельки", ["Кошелёк", "Вид", "Валюта", "Открыт", "Начальный\nостаток", "Остаток на\nначало периода",
                            "Остаток на\nконец периода", "Остаток, ₽", "В капитале", "Архив", "Комментарий"],
           data, [None, None, None, ex.DATE, ex.NUM, ex.NUM, ex.NUM, RUB, None, None, None], [22, 16, 9, 11, 13, 15, 15, 14, 11, 8, 30])


def sheet_trading(d: Data, wb) -> None:
    data = []
    for a in d.session.scalars(select(Account).order_by(Account.archived, Account.position, Account.id)):
        t = d.book.trading_by_id[a.id]
        b0 = fc.trading_balance(t, d.t0 - timedelta(microseconds=1))
        b1 = fc.trading_balance(t, d.t1)
        pnl = sum(v for at, v in t.pnl if d.t0 <= at <= d.t1)
        flows = [v for at, v in t.flows if d.t0 <= at <= d.t1]
        n = sum(1 for at, _ in t.pnl if d.t0 <= at <= d.t1)
        data.append([a.name, a.base_currency, "Да" if a.in_capital else "Нет", b0, n, pnl,
                     sum(x for x in flows if x > 0), -sum(x for x in flows if x < 0), b1, d.rub(b1, a.base_currency),
                     sum(v * d.rate(at.date(), a.base_currency) for at, v in t.pnl if d.t0 <= at <= d.t1)])
    _table(wb, "Трейдинг", ["Торговый счёт", "Валюта", "В капитале", "Баланс на\nначало периода", "Сделок", "Результат\nсделок",
                            "Пополнения", "Выводы и\nвыплаты", "Баланс на\nконец периода", "Баланс, ₽", "Результат, ₽"],
           data, [None, None, None, ex.NUM, "0", ex.NUM, ex.NUM, ex.NUM, ex.NUM, RUB, RUB], [24, 9, 11, 15, 9, 13, 13, 13, 15, 14, 14])


def sheet_budgets(d: Data, wb) -> None:
    data = []
    near = float(fin.settings_svc.get_all(d.session)["fin_budget_near"])
    m = date(d.start.year, d.start.month, 1)
    while m <= d.end:
        for b in fc.budget_status(d.book, d.rate, m, fin.budgets_for(d.session, m), near):
            if b["budget"] is None and not b["spent"]:
                continue
            st = {"ok": "✅ В норме", "near": "⚠ Близко к лимиту", "over": "⛔ Превышен"}.get(b["status"], "Без бюджета")
            data.append([calc.period_label("month", m), b["category"], b["budget"], b["spent"], b["remaining"], b["used"], st])
        m = calc.next_period_start("month", m)
    ws = _table(wb, "Бюджеты", ["Месяц", "Категория", "Бюджет, ₽", "Потрачено, ₽", "Остаток, ₽", "Использовано, %", "Статус"],
                data, [None, None, RUB, RUB, RUB, ex.PCT, None], [16, 26, 13, 13, 13, 13, 18])
    if data:
        ex.status_colors(ws, f"G2:G{len(data) + 1}")


def sheet_recurring(d: Data, wb) -> None:
    units = {"day": "дн.", "week": "нед.", "month": "мес.", "year": "г."}
    data = []
    for r in d.session.scalars(select(FinRecurring).order_by(FinRecurring.active.desc(), FinRecurring.next_date)):
        w = d.session.get(Wallet, r.wallet_id) if r.wallet_id else None
        c = d.session.get(FinCategory, r.category_id) if r.category_id else None
        data.append([r.name, OP_RU.get(r.kind), r.amount, w.currency if w else "RUB", f"каждые {r.every} {units[r.unit]}",
                     r.next_date, r.end_date, w.name if w else None, c.name if c else None,
                     fc.monthly_equivalent(r.amount, r.every, r.unit), "Да" if r.auto_create else "Нет",
                     "Да" if r.active else "Нет", r.comment])
    _table(wb, "Регулярные платежи", ["Название", "Тип", "Сумма", "Валюта", "Периодичность", "Следующая\nдата", "До", "Кошелёк",
                                      "Категория", "В месяц", "Автосоздание", "Активен", "Комментарий"],
           data, [None, None, ex.NUM, None, None, ex.DATE, ex.DATE, None, None, ex.NUM, None, None, None],
           [24, 10, 12, 8, 16, 12, 11, 16, 22, 12, 12, 9, 28])


def sheet_debts(d: Data, wb) -> None:
    data = []
    for x in d.session.scalars(select(FinDebt).order_by(FinDebt.closed, FinDebt.id)):
        bal = fc.debt_balance(d.book, d.book.debt_by_id[x.id], d.t1)
        data.append([x.name, "Я должен" if x.direction == "borrowed" else "Мне должны", x.currency, x.opened_at, x.due_date,
                     x.initial_balance, bal, d.rub(bal, x.currency), x.interest_rate, x.monthly_payment,
                     "Да" if x.closed else "Нет", x.comment])
    _table(wb, "Долги и кредиты", ["Название", "Направление", "Валюта", "Открыт", "Срок", "Начальный\nостаток", "Остаток",
                                   "Остаток, ₽", "Ставка,\n% годовых", "Платёж\nв месяц", "Закрыт", "Комментарий"],
           data, [None, None, None, ex.DATE, ex.DATE, ex.NUM, ex.NUM, RUB, ex.PCT, ex.NUM, None, None],
           [24, 13, 8, 11, 11, 13, 13, 14, 11, 12, 8, 28])


def sheet_holdings(d: Data, wb) -> None:
    kinds = {"stock": "Акция", "bond": "Облигация", "fund": "Фонд", "crypto": "Крипта", "deposit": "Вклад", "other": "Другое"}
    data = []
    for h in d.session.scalars(select(FinHolding).order_by(FinHolding.archived, FinHolding.id)):
        p = fc.position(d.book, d.book.holding_by_id[h.id], d.t1)
        data.append([h.name, h.instrument.symbol if h.instrument else None, kinds.get(h.kind, h.kind), h.currency,
                     p.quantity, p.avg_price, h.price, h.price_at, p.cost, p.value, d.rub(p.value, h.currency), p.unrealized,
                     p.unrealized / p.cost if p.cost else None, p.realized, p.income, p.unrealized + p.realized + p.income])
    _table(wb, "Инвестиции", ["Позиция", "Тикер", "Вид", "Валюта", "Количество", "Средняя\nцена", "Текущая\nцена", "Цена на",
                              "Стоимость\nпокупки", "Оценка", "Оценка, ₽", "Нереализ.\nрезультат", "Нереализ.,\n%",
                              "Реализ.\nрезультат", "Дивиденды\nи купоны", "Итого\nрезультат"],
           data, [None, None, None, None, ex.NUM, ex.NUM, ex.NUM, ex.DATETIME, ex.NUM, ex.NUM, RUB, ex.NUM, ex.PCT, ex.NUM,
                  ex.NUM, ex.NUM], [22, 10, 10, 8, 11, 11, 11, 15, 13, 13, 14, 13, 11, 12, 12, 12])


# --- Сборка -----------------------------------------------------------------------------------------------------


def build(session: Session, f_from: date | None = None, f_to: date | None = None) -> tuple[bytes, tuple[date, date]]:
    fin.process_due(session)
    d = Data(session, f_from, f_to)
    wb = openpyxl.load_workbook(TEMPLATE)
    for name in ("Инструкция", "Фьючерсы"):
        if name in wb.sheetnames:
            wb.remove(wb[name])
    make_month_sheet(wb)
    sheet_operations(d, wb)
    n_weeks = sheet_week(d, wb)
    sheet_big_period(d, wb, "month", "Месяц")
    n_quarters = sheet_big_period(d, wb, "quarter", "Квартал")
    sheet_big_period(d, wb, "year", "Год")
    sheet_dashboard(d, wb, n_weeks, n_quarters)
    sheet_goals(d, wb, n_weeks)
    sheet_wallets(d, wb)
    sheet_trading(d, wb)
    sheet_budgets(d, wb)
    sheet_recurring(d, wb)
    sheet_debts(d, wb)
    sheet_holdings(d, wb)
    for ws in wb.worksheets:
        for row in ws.iter_rows(max_row=min(ws.max_row, 60)):
            for c in row:
                if isinstance(c.value, str) and "фьючерс" in c.value.lower():
                    c.value = _rename_trading(c.value)
        ws.sheet_view.tabSelected = False
    wb.active = 0
    wb.properties.title = f"Отчёт о финансах с {d.start:%d.%m.%Y} по {d.end:%d.%m.%Y}"
    wb.calculation.fullCalcOnLoad = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), (d.start, d.end)
