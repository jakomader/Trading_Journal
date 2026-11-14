"""SQLAlchemy-модели. Расчётные величины в БД не храним — их считает calc.py."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    UniqueConstraint,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

trade_tags = Table(
    "trade_tags",
    Base.metadata,
    Column("trade_id", ForeignKey("trades.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)

note_tags = Table(
    "note_tags",
    Base.metadata,
    Column("note_id", ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)

trade_executions = Table(
    "trade_executions",
    Base.metadata,
    Column("trade_id", ForeignKey("trades.id", ondelete="CASCADE"), primary_key=True),
    Column("attr_id", ForeignKey("trade_attrs.id", ondelete="CASCADE"), primary_key=True),
)

note_trades = Table(
    "note_trades",
    Base.metadata,
    Column("note_id", ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True),
    Column("trade_id", ForeignKey("trades.id", ondelete="CASCADE"), primary_key=True),
)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[object] = mapped_column(JSON)


class Account(Base):
    """Торговый счёт / портфель. Все расчёты ведутся в его базовой валюте."""

    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    base_currency: Mapped[str] = mapped_column(String(4), default="RUB")  # RUB | USD | USDT
    broker: Mapped[str | None] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str | None] = mapped_column(String(16))
    initial_deposit: Mapped[float] = mapped_column(Float, default=0.0)
    limit_day: Mapped[float] = mapped_column(Float, default=0.03)
    limit_week: Mapped[float] = mapped_column(Float, default=0.06)
    limit_quarter: Mapped[float] = mapped_column(Float, default=0.12)
    near_ratio: Mapped[float] = mapped_column(Float, default=0.75)
    grade_risk: Mapped[dict] = mapped_column(JSON, default=lambda: {"A+": 0.02, "A": 0.015, "B+": 0.01, "B": 0.005})
    goal_week: Mapped[float] = mapped_column(Float, default=0.015)
    goal_year: Mapped[float] = mapped_column(Float, default=0.30)
    position: Mapped[int] = mapped_column(Integer, default=0)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    # not_started | demo | ongoing | live | waiting_payment (как статусы Accounts в Notion)
    status: Mapped[str] = mapped_column(String(24), default="ongoing", server_default="ongoing")
    # Входит ли счёт в личный капитал (проп-счёт — обычно нет: это деньги фирмы)
    in_capital: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # Правила проп-фирмы (пусто — нет): макс. убыток от старта (доля), вид — static | trailing | trailing_lock
    # (плавающий от максимума до уровня старта), цель по прибыли (доля), минимум торговых дней, «день» фирмы
    prop_max_loss: Mapped[float | None] = mapped_column(Float)
    prop_max_loss_kind: Mapped[str | None] = mapped_column(String(16))
    prop_target: Mapped[float | None] = mapped_column(Float)
    prop_min_days: Mapped[int | None] = mapped_column(Integer)
    prop_daily_loss: Mapped[float | None] = mapped_column(Float)
    prop_tz: Mapped[str | None] = mapped_column(String(48))  # часовой пояс дня фирмы, напр. Europe/Prague
    prop_day_start: Mapped[int | None] = mapped_column(Integer)  # час начала дня фирмы (0 — полночь, 17 — 17:00)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    cash_flows: Mapped[list["CashFlow"]] = relationship(
        back_populates="account", lazy="selectin", order_by="CashFlow.at", cascade="all, delete-orphan"
    )


class CashFlow(Base):
    """Движение средств по счёту: пополнение (+), вывод или выплата пропа (−)."""

    __tablename__ = "cash_flows"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    amount: Mapped[float] = mapped_column(Float)  # в валюте счёта, со знаком
    kind: Mapped[str] = mapped_column(String(16), default="deposit")  # deposit | withdrawal | payout
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    account: Mapped["Account"] = relationship(back_populates="cash_flows")


class TradeAttr(Base):
    """Справочники сделки: таймфрейм входа, стиль торговли, модель входа (Execution в Notion)."""

    __tablename__ = "trade_attrs"
    __table_args__ = (UniqueConstraint("kind", "name", name="uq_trade_attr_kind_name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)  # timeframe | style | execution
    name: Mapped[str] = mapped_column(String(64))
    position: Mapped[int] = mapped_column(Integer, default=0)


class Instrument(Base):
    """Инструмент. Подгружается из поиска TradingView и кэшируется локально."""

    __tablename__ = "instruments"
    __table_args__ = (UniqueConstraint("symbol", "exchange", name="uq_instrument_symbol_exchange"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(64), index=True)
    exchange: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(String(255))
    type: Mapped[str | None] = mapped_column(String(32))  # stock | crypto | forex | futures | index | ...
    currency: Mapped[str | None] = mapped_column(String(8))
    logo_id: Mapped[str | None] = mapped_column(String(128))
    country: Mapped[str | None] = mapped_column(String(8))
    source: Mapped[str] = mapped_column(String(16), default="manual")  # tradingview | manual | import
    favorite: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")

    @property
    def name(self) -> str:
        return self.symbol


class Setup(Base):
    __tablename__ = "setups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    rules: Mapped[list | None] = mapped_column(JSON)  # чек-лист входа: правила сетапа
    manage_rules: Mapped[list | None] = mapped_column(JSON)  # правила сопровождения — отмечаются при закрытии
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    history: Mapped[list | None] = mapped_column(JSON)  # прежние версии: [{version, rules, manage_rules, until}]


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    color: Mapped[str | None] = mapped_column(String(16))
    kind: Mapped[str | None] = mapped_column(String(16))  # None — обычный тег | mistake — ошибка | emotion — эмоция


class Trade(Base):
    __tablename__ = "trades"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    entry_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    exit_at: Mapped[datetime | None] = mapped_column(DateTime)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"))
    direction: Mapped[str] = mapped_column(String(8))  # long | short
    setup_id: Mapped[int | None] = mapped_column(ForeignKey("setups.id", ondelete="SET NULL"))
    grade: Mapped[str | None] = mapped_column(String(4))  # A+ | A | B+ | B
    currency: Mapped[str] = mapped_column(String(4), default="RUB")  # RUB | USD | USDT
    # Курс USD/RUB (₽ за $), введённый вручную; иначе курс ЦБ на дату сделки.
    fx_rate_manual: Mapped[float | None] = mapped_column(Float)
    usd_rub: Mapped[float | None] = mapped_column(Float)  # курс USD/RUB, применённый к сделке
    # Курс пересчёта валюты сделки в валюту счёта (Excel: «Курс расчёта»).
    fx_rate: Mapped[float] = mapped_column(Float, default=1.0)
    fx_source: Mapped[str] = mapped_column(String(16), default="fixed")  # fixed|manual|cbr|default
    risk_pct: Mapped[float] = mapped_column(Float, default=0.0)
    entry_price: Mapped[float | None] = mapped_column(Float)
    exit_price: Mapped[float | None] = mapped_column(Float)
    stop_loss: Mapped[float | None] = mapped_column(Float)
    take_profit: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)
    leverage: Mapped[float | None] = mapped_column(Float)  # плечо (для доходности на маржу, как в карточке биржи)
    pnl: Mapped[float] = mapped_column(Float, default=0.0)
    commission: Mapped[float] = mapped_column(Float, default=0.0)
    plan_followed: Mapped[bool | None] = mapped_column(Boolean)
    checklist: Mapped[dict | None] = mapped_column(JSON)  # {правило: выполнено}
    manage_checklist: Mapped[dict | None] = mapped_column(JSON)  # правила сопровождения при закрытии
    checklist_reasons: Mapped[dict | None] = mapped_column(JSON)  # {правило: почему не выполнено}
    setup_version: Mapped[int | None] = mapped_column(Integer)  # версия правил сетапа, по которой отмечен чек-лист
    breakeven_at: Mapped[datetime | None] = mapped_column(DateTime)  # стоп перенесён на вход
    # Максимальное движение цены против позиции (MAE) и в её сторону (MFE) за время сделки, в единицах цены
    mae: Mapped[float | None] = mapped_column(Float)
    mfe: Mapped[float | None] = mapped_column(Float)
    excursion_at: Mapped[datetime | None] = mapped_column(DateTime)
    comment: Mapped[str | None] = mapped_column(Text)
    # closed — закрыта (в статистике), open — открыта (In Progress), missed — пропущенный сетап
    status: Mapped[str] = mapped_column(String(8), default="closed", server_default="closed", index=True)
    # Результат в R (как «RR/PnL» в Notion). Если задан — P&L = R × риск в деньгах.
    result_r: Mapped[float | None] = mapped_column(Float)
    timeframe_id: Mapped[int | None] = mapped_column(ForeignKey("trade_attrs.id", ondelete="SET NULL"))
    style_id: Mapped[int | None] = mapped_column(ForeignKey("trade_attrs.id", ondelete="SET NULL"))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("trades.id", ondelete="SET NULL"), index=True)
    review_html: Mapped[str | None] = mapped_column(Text)
    review_text: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16), default="manual")
    import_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp()
    )

    account: Mapped[Account] = relationship(lazy="joined")
    instrument: Mapped[Instrument] = relationship(lazy="joined")
    setup: Mapped[Setup | None] = relationship(lazy="joined")
    timeframe: Mapped[TradeAttr | None] = relationship(foreign_keys=[timeframe_id], lazy="joined")
    style: Mapped[TradeAttr | None] = relationship(foreign_keys=[style_id], lazy="joined")
    executions: Mapped[list[TradeAttr]] = relationship(
        secondary=trade_executions, lazy="selectin", order_by="TradeAttr.position"
    )
    copies: Mapped[list["Trade"]] = relationship(lazy="selectin", foreign_keys=[parent_id], viewonly=True)
    tags: Mapped[list[Tag]] = relationship(secondary=trade_tags, lazy="selectin", order_by="Tag.name")
    media: Mapped[list["Media"]] = relationship(
        back_populates="trade", lazy="selectin", order_by="Media.position", cascade="all, delete-orphan"
    )
    notes: Mapped[list["Note"]] = relationship(secondary=note_trades, back_populates="trades", lazy="selectin")
    updates: Mapped[list["TradeUpdate"]] = relationship(
        lazy="selectin", order_by="TradeUpdate.at", cascade="all, delete-orphan"
    )


class TradeUpdate(Base):
    """Запись по открытой позиции: что происходит, с датой (скриншоты — в медиа сделки, вид «update»)."""

    __tablename__ = "trade_updates"
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_id: Mapped[int] = mapped_column(ForeignKey("trades.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime)
    text: Mapped[str] = mapped_column(Text, default="")


class ReviewCard(Base):
    """Карточка дня или недели (Daily / Weekly Report Card): оценка процесса, фокус, ошибки, оценки сделок."""

    __tablename__ = "review_cards"
    __table_args__ = (UniqueConstraint("kind", "start", name="uq_review_card_kind_start"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))  # day | week
    start: Mapped[date] = mapped_column(Date, index=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # текстовые поля и оценки
    trade_grades: Mapped[dict | None] = mapped_column(JSON)  # {id сделки: оценка исполнения}
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp())


class PeriodReport(Base):
    """Отчёт за месяц или квартал: цифры считаются на лету, хранятся только ваши выводы."""

    __tablename__ = "period_reports"
    __table_args__ = (UniqueConstraint("kind", "start", name="uq_period_report_kind_start"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))  # month | quarter
    start: Mapped[date] = mapped_column(Date)
    conclusions_html: Mapped[str] = mapped_column(Text, default="")
    conclusions_text: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp())


class Media(Base):
    __tablename__ = "media"
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_id: Mapped[int | None] = mapped_column(ForeignKey("trades.id", ondelete="CASCADE"), index=True)
    note_id: Mapped[int | None] = mapped_column(ForeignKey("notes.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="other")  # entry|exit|htf|other|note
    caption: Mapped[str | None] = mapped_column(String(255))
    position: Mapped[int] = mapped_column(Integer, default=0)
    file_path: Mapped[str | None] = mapped_column(String(255))  # относительно data/media
    thumb_path: Mapped[str | None] = mapped_column(String(255))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    source_url: Mapped[str | None] = mapped_column(Text)
    link_only: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    trade: Mapped[Trade | None] = relationship(back_populates="media")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(255))
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    content_html: Mapped[str] = mapped_column(Text, default="")
    content_text: Mapped[str] = mapped_column(Text, default="")
    # Настрой плана (Narrative в Notion): bullish | bearish | neutral | day_off
    bias: Mapped[str | None] = mapped_column(String(16))
    void_reason: Mapped[str | None] = mapped_column(Text)  # план аннулирован: рынок пошёл против — почему
    instrument_id: Mapped[int | None] = mapped_column(ForeignKey("instruments.id", ondelete="SET NULL"))
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp()
    )

    instrument: Mapped[Instrument | None] = relationship(lazy="joined")
    tags: Mapped[list[Tag]] = relationship(secondary=note_tags, lazy="selectin", order_by="Tag.name")
    trades: Mapped[list[Trade]] = relationship(secondary=note_trades, back_populates="notes", lazy="selectin")


class NoteTemplate(Base):
    __tablename__ = "note_templates"
    type: Mapped[str] = mapped_column(String(32), primary_key=True)
    content_html: Mapped[str] = mapped_column(Text, default="")


class FxRate(Base):
    __tablename__ = "fx_rates"
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    rate: Mapped[float] = mapped_column(Float)
    cbr_date: Mapped[date | None] = mapped_column(Date)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())


class CsvMapping(Base):
    __tablename__ = "csv_mappings"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    mapping: Mapped[dict] = mapped_column(JSON)


# ---------------------------------------------------------------------------
# Личные финансы
# ---------------------------------------------------------------------------


class Wallet(Base):
    """Кошелёк: карта, наличные, банковский/брокерский счёт, крипта."""

    __tablename__ = "wallets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    kind: Mapped[str] = mapped_column(String(16), default="card")  # card|cash|bank|broker|crypto|other
    currency: Mapped[str] = mapped_column(String(4), default="RUB")
    initial_balance: Mapped[float] = mapped_column(Float, default=0.0)
    opened_at: Mapped[date] = mapped_column(Date)
    in_capital: Mapped[bool] = mapped_column(Boolean, default=True)
    color: Mapped[str | None] = mapped_column(String(16))
    position: Mapped[int] = mapped_column(Integer, default=0)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    comment: Mapped[str | None] = mapped_column(Text)


class FinCategory(Base):
    __tablename__ = "fin_categories"
    __table_args__ = (UniqueConstraint("kind", "name", name="uq_fin_category_kind_name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))  # income | expense
    name: Mapped[str] = mapped_column(String(128))
    color: Mapped[str | None] = mapped_column(String(16))
    position: Mapped[int] = mapped_column(Integer, default=0)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)


class FinDebt(Base):
    """Долг или кредит. borrowed — я должен, lent — мне должны."""

    __tablename__ = "fin_debts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    direction: Mapped[str] = mapped_column(String(8), default="borrowed")
    currency: Mapped[str] = mapped_column(String(4), default="RUB")
    initial_balance: Mapped[float] = mapped_column(Float, default=0.0)  # остаток на дату открытия без операции
    opened_at: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    interest_rate: Mapped[float | None] = mapped_column(Float)  # годовая, доля
    monthly_payment: Mapped[float | None] = mapped_column(Float)
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    comment: Mapped[str | None] = mapped_column(Text)


class FinHolding(Base):
    """Инвест-позиция: акция, облигация, фонд, крипта, вклад."""

    __tablename__ = "fin_holdings"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    instrument_id: Mapped[int | None] = mapped_column(ForeignKey("instruments.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16), default="stock")  # stock|bond|fund|crypto|deposit|other
    currency: Mapped[str] = mapped_column(String(4), default="RUB")
    price: Mapped[float | None] = mapped_column(Float)  # текущая цена за единицу (для вклада — стоимость)
    price_at: Mapped[datetime | None] = mapped_column(DateTime)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    comment: Mapped[str | None] = mapped_column(Text)

    instrument: Mapped[Instrument | None] = relationship(lazy="joined")


class FinRecurring(Base):
    """Регулярный платёж/поступление."""

    __tablename__ = "fin_recurring"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(8), default="expense")  # income | expense | transfer
    amount: Mapped[float] = mapped_column(Float)
    wallet_id: Mapped[int | None] = mapped_column(ForeignKey("wallets.id", ondelete="SET NULL"))
    to_wallet_id: Mapped[int | None] = mapped_column(ForeignKey("wallets.id", ondelete="SET NULL"))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("fin_categories.id", ondelete="SET NULL"))
    every: Mapped[int] = mapped_column(Integer, default=1)
    unit: Mapped[str] = mapped_column(String(8), default="month")  # day | week | month | year
    next_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    auto_create: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    comment: Mapped[str | None] = mapped_column(Text)


class FinOperation(Base):
    """Операция: доход, расход, перевод, долг, инвестиция."""

    __tablename__ = "fin_operations"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    kind: Mapped[str] = mapped_column(String(10), index=True)  # income|expense|transfer|debt|invest
    # income/expense/debt/invest — кошелёк операции; transfer — кошелёк-источник (или None, если источник — торговый счёт)
    wallet_id: Mapped[int | None] = mapped_column(ForeignKey("wallets.id", ondelete="CASCADE"), index=True)
    amount: Mapped[float] = mapped_column(Float)  # > 0, в валюте кошелька (для перевода — списано)
    flow: Mapped[str | None] = mapped_column(String(3))  # debt/invest: in — деньги пришли в кошелёк, out — ушли
    category_id: Mapped[int | None] = mapped_column(ForeignKey("fin_categories.id", ondelete="SET NULL"), index=True)
    description: Mapped[str | None] = mapped_column(String(255))
    comment: Mapped[str | None] = mapped_column(Text)
    # перевод
    to_wallet_id: Mapped[int | None] = mapped_column(ForeignKey("wallets.id", ondelete="CASCADE"))
    to_amount: Mapped[float | None] = mapped_column(Float)  # зачислено в валюте получателя
    trading_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    cash_flow_id: Mapped[int | None] = mapped_column(ForeignKey("cash_flows.id", ondelete="SET NULL"))
    # связи
    debt_id: Mapped[int | None] = mapped_column(ForeignKey("fin_debts.id", ondelete="CASCADE"))
    holding_id: Mapped[int | None] = mapped_column(ForeignKey("fin_holdings.id", ondelete="CASCADE"))
    quantity: Mapped[float | None] = mapped_column(Float)  # invest: количество бумаг
    recurring_id: Mapped[int | None] = mapped_column(ForeignKey("fin_recurring.id", ondelete="SET NULL"))
    import_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    wallet: Mapped[Wallet | None] = relationship(foreign_keys=[wallet_id], lazy="joined")
    to_wallet: Mapped[Wallet | None] = relationship(foreign_keys=[to_wallet_id], lazy="joined")
    category: Mapped[FinCategory | None] = relationship(lazy="joined")
    trading_account: Mapped[Account | None] = relationship(lazy="joined")
    debt: Mapped[FinDebt | None] = relationship(lazy="joined")
    holding: Mapped[FinHolding | None] = relationship(lazy="joined")


class FinBudget(Base):
    """Месячный бюджет категории расходов. month=None — для всех месяцев, иначе — на конкретный месяц."""

    __tablename__ = "fin_budgets"
    __table_args__ = (UniqueConstraint("category_id", "month", name="uq_fin_budget_cat_month"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("fin_categories.id", ondelete="CASCADE"))
    month: Mapped[date | None] = mapped_column(Date)
    amount: Mapped[float] = mapped_column(Float)


class FinPeriodGoal(Base):
    """Целевые сбережения конкретного периода (синяя ячейка в строке листа книги)."""

    __tablename__ = "fin_period_goals"
    __table_args__ = (UniqueConstraint("kind", "start", name="uq_fin_goal_kind_start"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))  # week | month | quarter | year
    start: Mapped[date] = mapped_column(Date)
    target: Mapped[float] = mapped_column(Float)


class Habit(Base):
    """Привычка или пункт распорядка дня (если задано время): в какие дни недели, сколько раз в день."""
    __tablename__ = "habits"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    emoji: Mapped[str | None] = mapped_column(String(16))
    color: Mapped[str | None] = mapped_column(String(16))
    time: Mapped[str | None] = mapped_column(String(5))  # "07:30" — пункт распорядка; None — в течение дня
    weekdays: Mapped[list] = mapped_column(JSON, default=lambda: [0, 1, 2, 3, 4, 5, 6])  # 0 — понедельник
    target: Mapped[int] = mapped_column(Integer, default=1)  # раз в день: 8 стаканов воды
    start_date: Mapped[date] = mapped_column(Date)
    position: Mapped[int] = mapped_column(Integer, default=0)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())


class HabitLog(Base):
    """Отметка привычки за день: сколько раз выполнено."""
    __tablename__ = "habit_logs"
    __table_args__ = (UniqueConstraint("habit_id", "day", name="uq_habit_log_day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    habit_id: Mapped[int] = mapped_column(ForeignKey("habits.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date)
    value: Mapped[int] = mapped_column(Integer, default=1)


class Task(Base):
    """Задача: срок, приоритет, список; done_at — когда выполнена."""
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    notes: Mapped[str | None] = mapped_column(Text)
    due: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[int] = mapped_column(Integer, default=0)  # 0 — обычная … 3 — срочно
    list_name: Mapped[str | None] = mapped_column(String(64))
    position: Mapped[int] = mapped_column(Integer, default=0)
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())


class Backtest(Base):
    """Бэктест: проверка сетапа на истории, всё в R; сделки — в backtest_trades."""
    __tablename__ = "backtests"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    setup_id: Mapped[int | None] = mapped_column(ForeignKey("setups.id", ondelete="SET NULL"))
    instrument: Mapped[str | None] = mapped_column(String(64))
    timeframe: Mapped[str | None] = mapped_column(String(16))
    period_from: Mapped[date | None] = mapped_column(Date)
    period_to: Mapped[date | None] = mapped_column(Date)
    fee_r: Mapped[float] = mapped_column(Float, default=0.0)  # комиссия и проскальзывание на сделку, в R
    rules: Mapped[str | None] = mapped_column(Text)
    conclusions: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())


class BacktestTrade(Base):
    """Сделка бэктеста: время на истории, цены (по желанию) и результат в R."""
    __tablename__ = "backtest_trades"
    id: Mapped[int] = mapped_column(primary_key=True)
    backtest_id: Mapped[int] = mapped_column(ForeignKey("backtests.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime)
    direction: Mapped[str] = mapped_column(String(5), default="long")
    entry: Mapped[float | None] = mapped_column(Float)
    stop: Mapped[float | None] = mapped_column(Float)
    take: Mapped[float | None] = mapped_column(Float)
    exit: Mapped[float | None] = mapped_column(Float)
    r: Mapped[float] = mapped_column(Float)
    tags: Mapped[list | None] = mapped_column(JSON)
    comment: Mapped[str | None] = mapped_column(Text)
    image_path: Mapped[str | None] = mapped_column(String(255))
    thumb_path: Mapped[str | None] = mapped_column(String(255))


class FinWish(Base):
    """Цель-покупка (машина, квартира, часы…): цена, фото, накопление — кошелёк или сумма вручную."""

    __tablename__ = "fin_wishes"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    price: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(4), default="RUB")
    wallet_id: Mapped[int | None] = mapped_column(ForeignKey("wallets.id", ondelete="SET NULL"))  # копится в этом кошельке
    saved: Mapped[float] = mapped_column(Float, default=0.0)  # если кошелёк не выбран — отложено вручную
    target_date: Mapped[date | None] = mapped_column(Date)
    url: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    photo_path: Mapped[str | None] = mapped_column(String(255))  # относительно data/media
    thumb_path: Mapped[str | None] = mapped_column(String(255))
    photo_crop: Mapped[list | None] = mapped_column(JSON)  # [x, y, w, h] в долях фото; None — по центру
    position: Mapped[int] = mapped_column(Integer, default=0)
    done_at: Mapped[date | None] = mapped_column(Date)  # куплено
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())


class FinMilestone(Base):
    """Этап цели по капиталу («флажок» на пути): название и сумма капитала в рублях."""

    __tablename__ = "fin_milestones"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    target: Mapped[float] = mapped_column(Float)
    position: Mapped[int] = mapped_column(Integer, default=0)  # порядок на пути; суммы по нему не убывают
