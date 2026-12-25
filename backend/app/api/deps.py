"""Общие зависимости роутеров."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..db import get_session
from ..services import trades as trades_svc

SessionDep = Depends(get_session)


@dataclass
class Scope:
    """Какой счёт смотрим и в какой валюте. account_id=None - все счета."""

    account_id: int | None
    currency: str | None


def scope(
    account_id: int | None = Query(default=None, description="Счёт; пусто — все счета"),
    currency: str | None = Query(
        default=None, pattern="^(RUB|USD|USDT)$", description="Валюта отображения"
    ),
) -> Scope:
    return Scope(account_id or None, currency)


def ledger_for(session: Session, scope: Scope) -> trades_svc.Ledger:
    return trades_svc.load_ledger(session, scope.account_id, scope.currency)


def not_found(what: str = "Объект") -> HTTPException:
    return HTTPException(404, f"{what} не найден")
