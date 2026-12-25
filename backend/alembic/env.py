"""Окружение Alembic: URL берётся из app.config (или из config.attributes["url"] в тестах)."""

from alembic import context
from app import config as app_config
from app import models  # noqa: F401 - регистрирует таблицы
from app.db import Base
from sqlalchemy import engine_from_config, pool

cfg = context.config
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=cfg.attributes.get("url") or app_config.db_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        {"sqlalchemy.url": cfg.attributes.get("url") or app_config.db_url()},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, render_as_batch=True
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
