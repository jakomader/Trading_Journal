"""Профиль: имя, персонаж, его вещи и первые шаги.

Хранится только то, что человек выбрал сам. Вещи и шаги считаются по записям журнала,
поэтому удалённые записи не оставляют следа и здесь.
"""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import (
    Account,
    FinMilestone,
    FinOperation,
    FinWish,
    HabitLog,
    Note,
    ReviewCard,
    Setting,
    Trade,
    Wallet,
)

KEY = "profile"

DEFAULTS: dict = {
    "name": "",
    "hero": "fox",
    "color": "red",
    "item": None,
    "sections": "both",  # both | money | trade - какие разделы показывать в меню
    "tour_done": False,
    "steps_hidden": False,
}

# Вещи даются за ведение журнала. За прибыль - нет: иначе журнал подталкивал бы к лишним сделкам.
# (id, название, раздел, сколько нужно, за что)
ITEMS = (
    ("cap", "Кепка", "money", 20, "Записать 20 операций"),
    ("backpack", "Рюкзак", "money", 3, "Поставить 3 цели: покупки или этапы капитала"),
    ("glasses", "Очки", "trade", 10, "Написать комментарий или разбор к 10 сделкам"),
    ("hat", "Шляпа", "trade", 20, "Закрыть 20 сделок по плану"),
    ("headphones", "Наушники", "trade", 5, "Сделать 5 заметок или карточек дня"),
    ("scarf", "Шарф", "both", 30, "Отметить привычки 30 раз"),
)


def _count(session: Session, model, *where) -> int:
    return session.scalar(select(func.count()).select_from(model).where(*where)) or 0


def _progress(session: Session) -> dict[str, int]:
    filled = or_(func.trim(Trade.comment) != "", func.trim(Trade.review_text) != "")
    return {
        "cap": _count(session, FinOperation),
        "backpack": _count(session, FinWish) + _count(session, FinMilestone),
        "glasses": _count(session, Trade, filled),
        "hat": _count(session, Trade, Trade.status == "closed", Trade.plan_followed.is_(True)),
        "headphones": _count(session, Note) + _count(session, ReviewCard),
        "scarf": _count(session, HabitLog, HabitLog.value > 0),
    }


def _shown(section: str, sections: str) -> bool:
    return "both" in (section, sections) or section == sections


def _steps(session: Session, sections: str) -> list[dict]:
    steps = [
        ("wallet", "money", "Создать кошелёк", "/fin/wallets?new=1", Wallet),
        ("operation", "money", "Записать первую операцию", "/fin/operations", FinOperation),
        ("wish", "money", "Поставить цель", "/fin/wishes", FinWish),
        ("account", "trade", "Создать торговый счёт", "/portfolio?new=1", Account),
        ("trade", "trade", "Записать первую сделку", "/trades/new", Trade),
    ]
    return [
        {"id": key, "title": title, "to": to, "done": _count(session, model) > 0}
        for key, section, title, to, model in steps
        if _shown(section, sections)
    ]


def get(session: Session) -> dict:
    row = session.get(Setting, KEY)
    data = {**DEFAULTS, **(row.value if row else {})}
    progress = _progress(session)
    items = [
        {
            "id": key,
            "name": name,
            "how": how,
            "done": min(progress[key], total),
            "total": total,
            "open": progress[key] >= total,
        }
        for key, name, section, total, how in ITEMS
        if _shown(section, data["sections"])
    ]
    if not any(i["id"] == data["item"] and i["open"] for i in items):
        data["item"] = None
    return {
        **data,
        "created": row is not None,
        "items": items,
        "steps": _steps(session, data["sections"]),
    }


def update(session: Session, values: dict) -> dict:
    row = session.get(Setting, KEY)
    data = {**(row.value if row else {}), **values}
    if row is None:
        session.add(Setting(key=KEY, value=data))
    else:
        row.value = data
    session.commit()
    return get(session)
