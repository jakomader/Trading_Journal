"""Импорт книги «Личные финансы» (.xlsx): операции, кошельки по «Способу», начальный капитал, цели периодов.

Лист «Фьючерсы» не импортируется: трейдинг в финансах - только журнал сделок через торговые счета.
"""

from __future__ import annotations

import hashlib
import io
from datetime import date, datetime

import openpyxl
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc
from ..models import FinCategory, FinOperation, FinPeriodGoal, Wallet
from . import settings as settings_svc

KIND_RU = {"доход": "income", "расход": "expense"}
WALLET_KIND = {
    "карта": "card",
    "наличные": "cash",
    "счёт": "bank",
    "счет": "bank",
    "брокерский счёт": "broker",
    "брокерский счет": "broker",
    "крипта": "crypto",
}
# лист → (вид периода, столбец начала, столбец цели) - номера столбцов с 0
GOAL_SHEETS = {
    "Неделя": ("week", 2, 11),
    "Месяц": ("month", 2, 11),
    "Квартал": ("quarter", 2, 16),
    "Год": ("year", 2, 16),
}
DEFAULT_GOALS = {"B5": "fin_goal_week", "B7": "fin_goal_quarter", "B9": "fin_goal_year"}


def _date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return None


def _num(v) -> float | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace(" ", "").replace(" ", "").replace(",", "."))
        except ValueError:
            return None
    return None


def _headers(ws) -> dict[str, int]:
    return {
        str(c.value).replace("\n", " ").strip().lower(): i for i, c in enumerate(ws[1]) if c.value
    }


def _col(h: dict[str, int], *names: str) -> int | None:
    for n in names:
        for k, i in h.items():
            if k.startswith(n):
                return i
    return None


def op_hash(
    at: date,
    kind: str,
    category: str | None,
    description: str | None,
    amount: float,
    wallet: str,
    n: int,
) -> str:
    raw = "|".join(
        [at.isoformat(), kind, category or "", description or "", f"{amount:.2f}", wallet, str(n)]
    )
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


def parse(content: bytes) -> dict:
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    except Exception as exc:
        raise HTTPException(422, f"Не удалось открыть файл: {exc}")
    if "Операции" not in wb.sheetnames:
        raise HTTPException(422, "В книге нет листа «Операции» — это не книга «Личные финансы»")
    ws = wb["Операции"]
    h = _headers(ws)
    c_date, c_kind, c_cat = _col(h, "дата"), _col(h, "тип"), _col(h, "категория")
    c_desc, c_sum, c_way, c_comm = (
        _col(h, "описание"),
        _col(h, "сумма, ₽", "сумма"),
        _col(h, "способ"),
        _col(h, "коммент"),
    )
    if None in (c_date, c_kind, c_sum):
        raise HTTPException(422, "На листе «Операции» не найдены столбцы «Дата», «Тип», «Сумма»")
    ops, errors = [], []
    for n, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        day = _date(row[c_date])
        if day is None:
            continue
        kind = KIND_RU.get(str(row[c_kind] or "").strip().lower())
        amount = _num(row[c_sum])
        if kind is None or amount is None:
            errors.append(f"Строка {n}: не распознан тип или сумма")
            continue
        ops.append(
            {
                "at": day,
                "kind": kind,
                "amount": abs(amount),
                "category": (str(row[c_cat]).strip() if c_cat is not None and row[c_cat] else None),
                "description": (
                    str(row[c_desc]).strip() if c_desc is not None and row[c_desc] else None
                ),
                "wallet": (
                    str(row[c_way]).strip() if c_way is not None and row[c_way] else "Карта"
                ),
                "comment": (
                    str(row[c_comm]).strip() if c_comm is not None and row[c_comm] else None
                ),
                "n": n,
            }
        )
    initial = _num(wb["Дашборд"]["B5"].value) if "Дашборд" in wb.sheetnames else None
    goals, starts = [], [o["at"] for o in ops]
    for sheet, (kind, c_start, c_goal) in GOAL_SHEETS.items():
        if sheet not in wb.sheetnames:
            continue
        for row in wb[sheet].iter_rows(min_row=2, values_only=True):
            if len(row) <= c_goal:
                break
            day = _date(row[c_start])
            if day is None:
                continue
            starts.append(day)
            target = _num(row[c_goal])
            if target is not None:
                goals.append(
                    {"kind": kind, "start": calc.period_bounds(kind, day)[0], "target": target}
                )
    defaults = {}
    if "Цели" in wb.sheetnames:
        for cell, key in DEFAULT_GOALS.items():
            v = _num(wb["Цели"][cell].value)
            if v is not None:
                defaults[key] = v
    return {
        "ops": ops,
        "initial": initial or 0.0,
        "start": min(starts) if starts else date.today(),
        "goals": goals,
        "defaults": defaults,
        "errors": errors,
        "skipped_sheets": [s for s in ("Фьючерсы",) if s in wb.sheetnames],
    }


def commit(
    session: Session, content: bytes, initial_wallet: str = "Карта", skip_duplicates: bool = True
) -> dict:
    data = parse(content)
    wallets = {w.name.lower(): w for w in session.scalars(select(Wallet))}
    created_wallets = []

    def wallet(name: str) -> Wallet:
        item = wallets.get(name.lower())
        if item is None:
            item = Wallet(
                name=name,
                kind=WALLET_KIND.get(name.lower(), "other"),
                currency="RUB",
                initial_balance=0.0,
                opened_at=data["start"],
                position=len(wallets),
            )
            session.add(item)
            session.flush()
            wallets[name.lower()] = item
            created_wallets.append(name)
        return item

    # Начальный капитал книги - начальный остаток основного кошелька (только для нового кошелька)
    is_new = initial_wallet.lower() not in wallets
    main = wallet(initial_wallet)
    if is_new and data["initial"]:
        main.initial_balance = data["initial"]
        main.opened_at = data["start"]
    cats = {(c.kind, c.name.lower()): c for c in session.scalars(select(FinCategory))}
    known = set(
        session.scalars(
            select(FinOperation.import_hash).where(FinOperation.import_hash.is_not(None))
        )
    )
    added = dup = 0
    new_cats = []
    for op in data["ops"]:
        hsh = op_hash(
            op["at"],
            op["kind"],
            op["category"],
            op["description"],
            op["amount"],
            op["wallet"],
            op["n"],
        )
        if skip_duplicates and hsh in known:
            dup += 1
            continue
        cat = None
        if op["category"]:
            cat = cats.get((op["kind"], op["category"].lower()))
            if cat is None:
                cat = FinCategory(
                    kind=op["kind"], name=op["category"], position=100 + len(new_cats)
                )
                session.add(cat)
                session.flush()
                cats[(op["kind"], op["category"].lower())] = cat
                new_cats.append(op["category"])
        item = wallet(op["wallet"])
        if item.opened_at > op["at"]:
            item.opened_at = op["at"]
        session.add(
            FinOperation(
                at=datetime.combine(op["at"], datetime.min.time()),
                kind=op["kind"],
                amount=op["amount"],
                wallet_id=item.id,
                category_id=cat.id if cat else None,
                description=op["description"],
                comment=op["comment"],
                import_hash=hsh,
            )
        )
        known.add(hsh)
        added += 1
    if data["defaults"]:
        settings_svc.update(session, data["defaults"])
    defaults = settings_svc.get_all(session)
    n_goals = 0
    for goal in data["goals"]:
        if goal["target"] == float(defaults.get(f"fin_goal_{goal['kind']}", -1)):
            continue
        row = session.scalar(
            select(FinPeriodGoal).where(
                FinPeriodGoal.kind == goal["kind"], FinPeriodGoal.start == goal["start"]
            )
        )
        if row is None:
            session.add(FinPeriodGoal(**goal))
        else:
            row.target = goal["target"]
        n_goals += 1
    session.commit()
    return {
        "added": added,
        "duplicates": dup,
        "wallets": created_wallets,
        "categories": new_cats,
        "goals": n_goals,
        "initial": data["initial"] if is_new else 0.0,
        "start": data["start"],
        "errors": data["errors"],
        "skipped_sheets": data["skipped_sheets"],
    }
