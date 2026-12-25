"""Хранение настроек (key-value JSON) и шаблонов заметок."""

from __future__ import annotations

import copy

from sqlalchemy.orm import Session

from .. import calc
from ..models import Account, NoteTemplate, Setting

# Глобальные настройки. Депозит, лимиты, риск по оценкам и цели - у каждого счёта свои (models.Account).
DEFAULTS: dict = {
    "default_usd_rate": 84.0,
    "rolling_window": 20,
    "display_currency": "RUB",
    # Целевые сбережения по умолчанию для периодов личных финансов (₽), как на листе «Цели» книги
    "fin_goal_week": 4000.0,
    "fin_goal_month": 17000.0,
    "fin_goal_quarter": 50000.0,
    "fin_goal_year": 200000.0,
    "fin_budget_near": 0.75,
    # «Три этажа денег»: быт покрыт активами на N месяцев расходов; второй этаж - капитал торговых счетов, $
    "fin_floor1_months": 12,
    "fin_floor2_usd": 100000.0,
    # Цель дохода в месяц (работа + трейдинг + доходы от капитала), ₽; дата - к которой хочу выйти (пусто - без срока)
    "fin_income_goal": 500000.0,
    "fin_income_goal_date": None,  # "2028-12-31"
    "fin_income_plan_start": None,  # месяц, с которого идёт план (ставится при изменении цели)
    "fin_income_count_work": True,
    "fin_income_tax": 0.13,  # налог с прибыли от сделок: цель - на руки, сделки должны дать больше  # вычитать средний доход от работы: портфелю нужно приносить цель минус работа
    # Общие правила чек-листа входа - показываются в каждой сделке вместе с правилами сетапа
    "common_rules": ["Риск по оценке сетапа", "Стоп стоит до входа", "Нет важных новостей"],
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

ACCOUNT_STATUSES = {
    "not_started": "Не начат",
    "demo": "Демо",
    "ongoing": "Активен",
    "live": "Live",
    "waiting_payment": "Ожидает выплату",
}

ATTR_KINDS = {
    "timeframe": "Таймфрейм входа",
    "style": "Стиль торговли",
    "execution": "Модель входа",
}
DEFAULT_ATTRS = {
    "timeframe": ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1"],
    "style": ["Скальпинг", "Интрадей", "Свинг", "Позиционная"],
    "execution": ["SNR", "FVG", "IDM", "Market Entry"],
}

NOTE_BIAS = {
    "bullish": "Бычий",
    "bearish": "Медвежий",
    "neutral": "Нейтральный",
    "day_off": "Выходной",
}

NOTE_TYPES = {
    "plan_day": "Торговый план на день",
    "plan_week": "Торговый план на неделю",
    "review_month": "Разбор месяца",
    "review_quarter": "Разбор квартала",
    "free": "Свободная заметка",
}


def _tf_blocks(n: int) -> str:
    return "".join("<p><strong>TF →</strong> </p><p></p>" for _ in range(n))


# Структура шаблонов повторяет THE EDGE JOURNAL (Notion): TDA → план → обновления → разбор → выводы.
DEFAULT_TEMPLATES = {
    "plan_day": (
        "<h2>TDA — анализ сверху вниз</h2>"
        + _tf_blocks(4)
        + "<h2>Торговый план</h2><p><strong>План:</strong> </p>"
        "<h3>Чек-лист перед входом</h3>"
        '<ul data-type="taskList">'
        '<li data-type="taskItem" data-checked="false"><p>Лимиты дня/недели в норме</p></li>'
        '<li data-type="taskItem" data-checked="false"><p>Сетап оценён (A+/A/B+/B), риск соответствует оценке</p></li>'
        '<li data-type="taskItem" data-checked="false"><p>Стоп и цель определены до входа</p></li>'
        '<li data-type="taskItem" data-checked="false"><p>Новости проверены, эмоционально спокоен</p></li>'
        "</ul>"
        "<h2>Обновления</h2><p></p>"
        "<h2>Разбор дня</h2>" + _tf_blocks(2) + "<h3>Выводы</h3><p></p>"
    ),
    "plan_week": (
        "<h2>TDA — анализ сверху вниз</h2>"
        + _tf_blocks(4)
        + "<h2>Торговый план на неделю</h2><p><strong>План:</strong> </p>"
        "<h3>Календарь событий</h3><p></p>"
        "<h2>Обновления</h2><p></p>"
        "<h2>Разбор недели</h2>" + _tf_blocks(2) + "<h3>Выводы</h3><p></p>"
    ),
    "review_month": (
        "<h2>Метрики месяца</h2><p><em>Что улучшилось / ухудшилось по сравнению с прошлым месяцем? Почему?</em></p>"
        "<ul><li><p></p></li></ul>"
        "<h2>Выводы по сделкам</h2><p><em>Сильные и слабые стороны, ошибки исполнения.</em></p><ul><li><p></p></li></ul>"
        "<h2>Итог</h2><p><em>Что работает? Что не работает? Следующие шаги.</em></p>"
        "<h3>Ключевые уроки</h3><ul><li><p></p></li></ul>"
    ),
    "review_quarter": (
        "<h2>Метрики квартала</h2><p><em>Что улучшилось / ухудшилось по сравнению с прошлым кварталом? Почему?</em></p>"
        "<ul><li><p></p></li></ul>"
        "<h2>Выполнение целей</h2><p></p>"
        "<h2>Выводы по сделкам</h2><p><em>Сильные и слабые стороны, ошибки исполнения.</em></p><ul><li><p></p></li></ul>"
        "<h2>Риск-менеджмент и лимиты</h2><p></p>"
        "<h2>Итог и план на следующий квартал</h2>"
        "<h3>Ключевые уроки</h3><ul><li><p></p></li></ul>"
    ),
    "free": "<p></p>",
    "trade": (
        "<h2>Сделка — момент выхода</h2><p><em>График после сделки (Ctrl+V скриншот).</em></p><p></p>"
        "<h2>Идея</h2>" + _tf_blocks(3) + "<h2>Анализ</h2><h3>Выводы</h3><p></p>"
    ),
}

TEMPLATE_TYPES = {"trade": "Разбор сделки"}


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
        grade_risk={
            k: float(v) for k, v in (account.grade_risk or ACCOUNT_DEFAULTS["grade_risk"]).items()
        },
        cash_flows=tuple((f.at, f.amount) for f in account.cash_flows),
    )


def get_templates(session: Session) -> dict[str, str]:
    data = dict(DEFAULT_TEMPLATES)
    for template in session.query(NoteTemplate).all():
        data[template.type] = template.content_html
    return data


def set_template(session: Session, note_type: str, html: str) -> None:
    row = session.get(NoteTemplate, note_type)
    if row is None:
        session.add(NoteTemplate(type=note_type, content_html=html))
    else:
        row.content_html = html
    session.commit()


def seed_defaults(session: Session) -> None:
    """Справочники таймфреймов, стилей и моделей входа при первом запуске."""
    from ..models import TradeAttr
    from . import finance

    finance.seed(session)
    if session.query(TradeAttr).first() is not None:
        return
    for kind, names in DEFAULT_ATTRS.items():
        for pos, name in enumerate(names):
            session.add(TradeAttr(kind=kind, name=name, position=pos))
    session.commit()
