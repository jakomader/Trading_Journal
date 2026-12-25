"""Импорт Excel/CSV, экспорт xlsx/csv, бэкапы."""

from __future__ import annotations

from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CsvMapping
from ..schemas import CsvCommitIn, CsvMappingIn, ImportCommitIn
from ..services import backup as backup_svc
from ..services import export as export_svc
from ..services import (
    import_csv,
    import_excel,
)
from ..services import report as report_svc
from ..services import trades as trades_svc
from ..services.parsing import ParseError
from .deps import Scope, SessionDep, ledger_for, scope

router = APIRouter(prefix="/api", tags=["Импорт и экспорт"])


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(422, str(exc))


# Excel


@router.post("/import/excel/preview")
async def excel_preview(
    file: UploadFile = File(...), account_id: int | None = None, session: Session = SessionDep
):
    data = await file.read()
    token = import_excel.save_upload(data)
    try:
        return import_excel.preview(session, token, account_id)
    except (ParseError, KeyError, ValueError) as exc:
        raise _bad(exc) from None
    except Exception as exc:  # повреждённый файл и т.п.
        raise HTTPException(422, f"Не удалось прочитать файл: {exc}") from None


@router.post("/import/excel/commit")
def excel_commit(data: ImportCommitIn, session: Session = SessionDep):
    try:
        return import_excel.commit(session, data)
    except (ParseError, FileNotFoundError) as exc:
        raise _bad(exc) from None


# CSV


@router.post("/import/csv/preview")
async def csv_preview(file: UploadFile = File(...), session: Session = SessionDep):
    token = import_csv.save_upload(await file.read())
    try:
        return import_csv.preview(session, token)
    except ParseError as exc:
        raise _bad(exc) from None


@router.post("/import/csv/dry-run")
def csv_dry_run(data: CsvCommitIn, session: Session = SessionDep):
    try:
        return import_csv.dry_run(session, data.token, data.mapping, data.options, data.account_id)
    except (ParseError, FileNotFoundError) as exc:
        raise _bad(exc) from None


@router.post("/import/csv/commit")
def csv_commit(data: CsvCommitIn, session: Session = SessionDep):
    try:
        return import_csv.commit(session, data)
    except (ParseError, FileNotFoundError) as exc:
        raise _bad(exc) from None


@router.get("/import/csv/mappings")
def list_mappings(session: Session = SessionDep):
    return [
        {"id": m.id, "name": m.name, "mapping": m.mapping}
        for m in session.scalars(select(CsvMapping).order_by(CsvMapping.name))
    ]


@router.post("/import/csv/mappings", status_code=201)
def save_mapping(data: CsvMappingIn, session: Session = SessionDep):
    mapping = session.scalar(select(CsvMapping).where(CsvMapping.name == data.name)) or CsvMapping(
        name=data.name
    )
    mapping.mapping = data.mapping
    session.add(mapping)
    session.commit()
    return {"id": mapping.id, "name": mapping.name, "mapping": mapping.mapping}


@router.delete("/import/csv/mappings/{mapping_id}", status_code=204)
def delete_mapping(mapping_id: int, session: Session = SessionDep):
    mapping = session.get(CsvMapping, mapping_id)
    if mapping:
        session.delete(mapping)
        session.commit()


# Экспорт


def _filename(ledger: trades_svc.Ledger, ext: str) -> str:
    who = ledger.account.name if ledger.account and not ledger.is_combined else "Все счета"
    return f"Отчёт о торговле — {who} — {date.today():%Y-%m-%d}.{ext}"


def _disposition(name: str) -> dict:
    return {
        "Content-Disposition": f'attachment; filename="journal.{name.rsplit(".", 1)[-1]}"; '
        f"filename*=UTF-8''{quote(name)}"
    }


def _export_ctx(session: Session, scope: Scope, filters: trades_svc.Filters) -> export_svc.Ctx:
    from ..services import settings as settings_svc

    ledger = ledger_for(session, scope)
    return export_svc.Ctx(
        session=session,
        ledger=ledger,
        rows=trades_svc.apply_filters(ledger, filters),
        others=trades_svc.apply_filters_others(ledger, filters),
        filters_text=export_svc.filters_text(filters),
        window=int(settings_svc.get_all(session)["rolling_window"]),
    )


@router.get("/export/xlsx")
def export_xlsx(
    images: bool = True,
    account_scope: Scope = Depends(scope),
    filters: trades_svc.Filters = Depends(trades_svc.filters_from_query),
    session: Session = SessionDep,
):
    """Полная книга: листы исходного Excel-журнала + всё из приложения. images=false - без картинок (лёгкий файл)."""
    ctx = _export_ctx(session, account_scope, filters)
    data, period = report_svc.build(ctx, filters.date_from, filters.date_to, with_images=images)
    name = _filename(ctx.ledger, "xlsx").replace(
        f"{date.today():%Y-%m-%d}", f"с {period[0]:%d.%m.%Y} по {period[1]:%d.%m.%Y}"
    )
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=_disposition(name),
    )


@router.get("/export/csv")
def export_csv(
    account_scope: Scope = Depends(scope),
    filters: trades_svc.Filters = Depends(trades_svc.filters_from_query),
    session: Session = SessionDep,
):
    ctx = _export_ctx(session, account_scope, filters)
    return Response(
        export_svc.build_csv(ctx),
        media_type="text/csv; charset=utf-8",
        headers=_disposition(_filename(ctx.ledger, "csv")),
    )


# Бэкапы


@router.post("/backup", status_code=201)
def make_backup():
    path = backup_svc.create_backup()
    return {"name": path.name, "size": path.stat().st_size, "path": str(path)}


@router.get("/backup")
def backups():
    return backup_svc.list_backups()


@router.delete("/backup/{name}", status_code=204)
def delete_backup(name: str):
    path = backup_svc.backup_path(name)
    if path is None:
        raise HTTPException(404, "Бэкап не найден")
    path.unlink()


@router.get("/backup/{name}")
def download_backup(name: str):
    path = backup_svc.backup_path(name)
    if path is None:
        raise HTTPException(404, "Бэкап не найден")
    return FileResponse(path, media_type="application/zip", filename=path.name)
