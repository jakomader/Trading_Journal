"""Синхронизация через папку облака."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..services import sync as sync_svc

router = APIRouter(prefix="/api/sync", tags=["Синхронизация"])


class SyncDirIn(BaseModel):
    dir: str | None = None


class SyncIn(BaseModel):
    mode: str | None = None  # None | push | pull


@router.get("")
def status():
    return sync_svc.status()


@router.put("")
def set_dir(data: SyncDirIn):
    try:
        return sync_svc.set_dir(data.dir)
    except sync_svc.SyncError as e:
        raise HTTPException(422, str(e)) from e


@router.post("")
def run(data: SyncIn):
    if data.mode not in (None, "push", "pull"):
        raise HTTPException(422, "mode: push или pull")
    try:
        return sync_svc.sync(data.mode)
    except sync_svc.SyncConflict as e:
        raise HTTPException(409, {"message": str(e), "cloud": e.cloud}) from e
    except sync_svc.SyncError as e:
        raise HTTPException(422, str(e)) from e
