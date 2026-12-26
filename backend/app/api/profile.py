"""Профиль и персонаж."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy.orm import Session

from ..schemas import ProfileIn
from ..services import profile as profile_svc
from .deps import SessionDep

router = APIRouter(prefix="/api", tags=["Профиль"])


@router.get("/profile")
def get_profile(session: Session = SessionDep):
    return profile_svc.get(session)


@router.put("/profile")
def put_profile(data: ProfileIn, session: Session = SessionDep):
    return profile_svc.update(session, data.model_dump(exclude_unset=True))
