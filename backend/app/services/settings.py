"""Хранение настроек (key-value JSON) и шаблонов заметок."""
from __future__ import annotations

import copy

from sqlalchemy.orm import Session

from .. import calc
from ..models import Account, NoteTemplate, Setting

# Глобальные настройки. Депозит, лимиты, риск по оценкам и цели — у каждого счёта свои (models.Account).
DEFAULTS: dict = {
    "default_usd_rate": 84.0,
    "rolling_window": 20,
    "display_currency": "RUB",
}

ACCOUNT_DEFAULTS: dict = {
    "base_currency": "RUB",
    "initial_deposit": 100_000.0,
    "limit_day": 0.03,
    "limit_week": 0.06,
    "limit_quarter": 0.12,
    "near_ratio": 0.75,
    "grade_risk": {"A+": 0.02, "A": 0.015, "B+": 0.01, "B": 0.005},
    "goal_week": 0.015,
    "goal_year": 0.30,
}

NOTE_TYPES = {
    "plan_day": "Торговый план на день",
    "plan_week": "Торговый план на неделю",
    "review_month": "Разбор месяца",
    "review_quarter": "Разбор квартала",
    "free": "Свободная заметка",
}

DEFAULT_TEMPLATES = {
    "plan_day": (
        "<h2>Контекст рынка</h2><p></p>"
        "<h2>Ключевые уровни</h2><ul><li><p></p></li></ul>"
        "<h2>Сценарии</h2><ul><li><p>Основной: </p></li><li><p>Альтернативный: </p></li></ul>"
        "<h2>Новости и события</h2><p></p>"
        "<h2>Чек-лист перед входом</h2>"
        '<ul data-type="taskList">'
        '<li data-type="taskItem" data-checked="false"><p>Лимиты дня/недели в норме</p></li>'
        '<li data-type="taskItem" data-checked="false"><p>Сетап оценён (A+/A/B+/B), риск соответствует оценке</p></li>'
        '<li data-type="taskItem" data-checked="false"><p>Стоп и цель определены до входа</p></li>'
        '<li data-type="taskItem" data-checked="false"><p>Эмоционально спокоен</p></li>'
        "</ul>"
        "<h2>Итоги дня</h2><p></p>"
    ),
    "plan_week": (
        "<h2>Цели недели</h2><ul><li><p></p></li></ul>"
        "<h2>Картина на старших ТФ</h2><p></p>"
        "<h2>Инструменты в фокусе</h2><ul><li><p></p></li></ul>"
        "<h2>Календарь событий</h2><p></p>"
        "<h2>Правила на неделю</h2>"
        '<ul data-type="taskList">'
        '<li data-type="taskItem" data-checked="false"><p>Не больше N сделок в день</p></li>'
        '<li data-type="taskItem" data-checked="false"><p>Только сетапы A+/A при просадке</p></li>'
        "</ul>"
        "<h2>Итоги недели</h2><p></p>"
    ),
    "review_month": (
        "<h2>Итоги месяца</h2><p></p>"
        "<h2>Что работало</h2><ul><li><p></p></li></ul>"
        "<h2>Ошибки и нарушения плана</h2><ul><li><p></p></li></ul>"
        "<h2>Лучшие и худшие сделки</h2><p></p>"
        "<h2>Выводы и изменения на следующий месяц</h2><ul><li><p></p></li></ul>"
    ),
    "review_quarter": (
        "<h2>Итоги квартала</h2><p></p>"
        "<h2>Выполнение целей</h2><p></p>"
        "<h2>Сильные сетапы</h2><ul><li><p></p></li></ul>"
        "<h2>Слабые места</h2><ul><li><p></p></li></ul>"
        "<h2>Риск-менеджмент и лимиты</h2><p></p>"
        "<h2>План на следующий квартал</h2><ul><li><p></p></li></ul>"
    ),
    "free": "<p></p>",
}


def get_all(session: Session) -> dict:
    data = copy.deepcopy(DEFAULTS)
    for row in session.query(Setting).all():
        data[row.key] = row.value
    return data


def update(session: Session, values: dict) -> dict:
    for key, value in values.items():
        if key not in DEFAULTS or value is None:
            continue
        row = session.get(Setting, key)
        if row is None:
            session.add(Setting(key=key, value=value))
        else:
            row.value = value
    session.commit()
    return get_all(session)


def calc_settings(account: Account) -> calc.CalcSettings:
    return calc.CalcSettings(
        initial_deposit=float(account.initial_deposit),
        limit_day=float(account.limit_day),
        limit_week=float(account.limit_week),
        limit_quarter=float(account.limit_quarter),
        near_ratio=float(account.near_ratio),
        goal_week=float(account.goal_week),
        goal_year=float(account.goal_year),
        grade_risk={k: float(v) for k, v in (account.grade_risk or ACCOUNT_DEFAULTS["grade_risk"]).items()},
    )


def get_templates(session: Session) -> dict[str, str]:
    data = dict(DEFAULT_TEMPLATES)
    for t in session.query(NoteTemplate).all():
        data[t.type] = t.content_html
    return data


def set_template(session: Session, note_type: str, html: str) -> None:
    row = session.get(NoteTemplate, note_type)
    if row is None:
        session.add(NoteTemplate(type=note_type, content_html=html))
    else:
        row.content_html = html
    session.commit()
