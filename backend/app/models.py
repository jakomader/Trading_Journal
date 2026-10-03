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


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    color: Mapped[str | None] = mapped_column(String(16))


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
    volume: Mapped[float | None] = mapped_column(Float)
    leverage: Mapped[float | None] = mapped_column(Float)  # плечо (для доходности на маржу, как в карточке биржи)
    pnl: Mapped[float] = mapped_column(Float, default=0.0)
    commission: Mapped[float] = mapped_column(Float, default=0.0)
    plan_followed: Mapped[bool | None] = mapped_column(Boolean)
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
