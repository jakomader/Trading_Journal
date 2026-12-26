"""FastAPI-приложение: API, медиа и собранный фронтенд."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .api import (
    accounts,
    backtests,
    dicts,
    finance,
    io,
    market,
    media,
    notes,
    planner,
    profile,
    reports,
    settings,
    stats,
    trades,
)

FIELD_NAMES = {
    "grade": "Оценка",
    "entry_at": "Дата входа",
    "risk_pct": "Риск %",
    "pnl": "Результат",
    "account_id": "Счёт",
    "direction": "Направление",
    "currency": "Валюта",
    "instrument": "Инструмент",
    "name": "Название",
    "initial_deposit": "Начальный депозит",
    "title": "Заголовок",
    "fx_rate_manual": "Курс USD/RUB",
}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from . import db
    from .services.settings import seed_defaults

    try:
        with db.SessionLocal() as session:
            seed_defaults(session)
    except (
        Exception
    ):  # таблиц ещё нет (миграции не применены) - справочники создадутся при следующем запуске
        pass
    yield


def create_app() -> FastAPI:
    config.ensure_dirs()
    app = FastAPI(title="Торговый журнал", version="1.1.0", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        """Ошибки валидации - по-русски и с названием поля."""
        errors = []
        for e in exc.errors():
            loc = [str(x) for x in e.get("loc", []) if x not in ("body", "query", "path")]
            field = FIELD_NAMES.get(loc[-1], loc[-1]) if loc else ""
            msg = str(e.get("msg", "")).removeprefix("Value error, ")
            if e.get("type") == "literal_error" and loc and loc[-1] == "grade":
                msg = "допустимы только A+, A, B+, B"
            if e.get("type") == "missing":
                msg = "обязательное поле"
            errors.append({"field": ".".join(loc), "message": f"{field}: {msg}" if field else msg})
        return JSONResponse(status_code=422, content={"detail": errors})

    for r in (
        accounts,
        trades,
        dicts,
        settings,
        stats,
        market,
        reports,
        media,
        notes,
        io,
        finance,
        backtests,
        planner,
        profile,
    ):
        app.include_router(r.router)

    app.mount("/media", StaticFiles(directory=config.MEDIA_DIR, check_dir=False), name="media")

    dist = config.FRONTEND_DIST
    if (dist / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "Не найдено"}, status_code=404)
            file = (dist / path).resolve()
            if path and file.is_file() and dist.resolve() in file.parents:
                return FileResponse(file)
            return FileResponse(dist / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        def no_frontend():
            return JSONResponse(
                {
                    "detail": "Фронтенд не собран: выполните `make build` (или `npm run build` в frontend/)."
                }
            )

    return app


app = create_app()
