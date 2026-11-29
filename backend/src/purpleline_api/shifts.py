"""Nöbet vardiyaları (web arayüzü için).

- Ekibin her üyesi takvimi ve şu anki nöbetçiyi görür.
- Vardiya ekleme/düzenleme/silme: ekip yöneticisi (admin) ve kurucusu (owner).
- Aynı seviyede (birincil ya da yedek) vardiyalar çakışamaz; bir anda tek birincil, tek yedek nöbetçi olur.
- Saat bilgisi olmayan (saat dilimi belirtilmemiş) zamanlar ekibin saat dilimine göre yorumlanır.
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from purpleline_api import oncall
from purpleline_api.auth import CurrentUser
from purpleline_api.db import get_session
from purpleline_api.models import Membership, Shift, ShiftLevel, Team, TeamRole
from purpleline_api.teams import team_access

router = APIRouter(prefix="/teams/{slug}", tags=["nöbet"])
log = logging.getLogger("purpleline_api.shifts")
SessionDep = Annotated[Session, Depends(get_session)]

MIN_SHIFT = timedelta(minutes=15)
MAX_SHIFT = timedelta(days=31)
MAX_RANGE = timedelta(days=62)

Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class ShiftIn(BaseModel):
    user_id: int
    starts_at: datetime
    ends_at: datetime
    level: ShiftLevel = ShiftLevel.PRIMARY
    note: Note | None = None


class ShiftUpdate(BaseModel):
    user_id: int | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    level: ShiftLevel | None = None
    note: Note | None = None


class PersonOut(BaseModel):
    user_id: int
    name: str
    phone: str | None


class ShiftOut(BaseModel):
    id: int
    level: ShiftLevel
    starts_at: datetime
    ends_at: datetime
    note: str | None
    person: PersonOut


class GapOut(BaseModel):
    starts_at: datetime
    ends_at: datetime


class OnCallOut(BaseModel):
    at: datetime
    timezone: str
    primary: ShiftOut | None
    secondary: ShiftOut | None
    upcoming: list[ShiftOut]


def shift_out(s: Shift) -> ShiftOut:
    return ShiftOut(id=s.id, level=ShiftLevel(s.level), starts_at=s.starts_at, ends_at=s.ends_at, note=s.note,
                    person=PersonOut(user_id=s.user_id, name=s.user.name, phone=s.user.phone))


def as_aware(dt: datetime, team: Team) -> datetime:
    """Saat dilimi yoksa ekibin saat dilimiyle yorumla; hepsini UTC'ye çevir."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(team.timezone))
    return dt.astimezone(UTC)


def _range(team: Team, start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
    now = datetime.now(UTC)
    s = as_aware(start, team) if start else now - timedelta(days=1)
    e = as_aware(end, team) if end else s + timedelta(days=14)
    if e <= s:
        raise HTTPException(400, "Bitiş zamanı başlangıçtan sonra olmalı")
    if e - s > MAX_RANGE:
        raise HTTPException(400, "En fazla 62 günlük aralık sorgulanabilir")
    return s, e


def _validate(session: Session, team: Team, user_id: int, start: datetime, end: datetime,
              level: int, exclude_id: int | None = None) -> None:
    if end <= start:
        raise HTTPException(400, "Vardiyanın bitişi başlangıcından sonra olmalı")
    if end - start < MIN_SHIFT:
        raise HTTPException(400, "Vardiya en az 15 dakika olmalı")
    if end - start > MAX_SHIFT:
        raise HTTPException(400, "Bir vardiya en fazla 31 gün olabilir; daha uzun nöbetleri parçalara bölün")
    if not session.scalar(select(Membership.id).where(Membership.team_id == team.id, Membership.user_id == user_id)):
        raise HTTPException(400, "Nöbetçi bu ekibin üyesi olmalı")
    # Aynı anda iki istek çakışan vardiya eklemesin: ekip satırını kilitle
    session.scalar(select(Team.id).where(Team.id == team.id).with_for_update())
    clash = oncall.find_overlap(session, team.id, level, start, end, exclude_id)
    if clash:
        kind = "birincil" if level == ShiftLevel.PRIMARY else "yedek"
        raise HTTPException(409, f"Bu saatlerde zaten {kind} nöbetçi var: {clash.user.name} "
                                 f"({clash.starts_at.isoformat()} - {clash.ends_at.isoformat()})")


@router.get("/shifts", response_model=list[ShiftOut])
def list_shifts(slug: str, user: CurrentUser, session: SessionDep,
                start: Annotated[datetime | None, Query()] = None,
                end: Annotated[datetime | None, Query()] = None) -> list[ShiftOut]:
    team, _ = team_access(session, slug, user)
    s, e = _range(team, start, end)
    return [shift_out(x) for x in oncall.shifts_between(session, team.id, s, e)]


@router.get("/oncall", response_model=OnCallOut)
def current_on_call(slug: str, user: CurrentUser, session: SessionDep) -> OnCallOut:
    team, _ = team_access(session, slug, user)
    now = datetime.now(UTC)
    cur = oncall.on_call_at(session, team.id, now)
    return OnCallOut(
        at=now, timezone=team.timezone,
        primary=shift_out(cur[ShiftLevel.PRIMARY]) if cur[ShiftLevel.PRIMARY] else None,
        secondary=shift_out(cur[ShiftLevel.SECONDARY]) if cur[ShiftLevel.SECONDARY] else None,
        upcoming=[shift_out(x) for x in oncall.next_shifts(session, team.id, now, 5)],
    )


@router.get("/gaps", response_model=list[GapOut])
def coverage_gaps(slug: str, user: CurrentUser, session: SessionDep,
                  start: Annotated[datetime | None, Query()] = None,
                  end: Annotated[datetime | None, Query()] = None,
                  level: ShiftLevel = ShiftLevel.PRIMARY) -> list[GapOut]:
    """Nöbetçisi olmayan aralıklar (varsayılan: önümüzdeki 14 gün, birincil)."""
    team, _ = team_access(session, slug, user)
    s, e = _range(team, start or datetime.now(UTC), end)
    return [GapOut(starts_at=g.starts_at, ends_at=g.ends_at) for g in oncall.gaps(session, team.id, s, e, level)]


@router.post("/shifts", response_model=ShiftOut, status_code=201)
def create_shift(slug: str, body: ShiftIn, user: CurrentUser, session: SessionDep) -> ShiftOut:
    team, _ = team_access(session, slug, user, TeamRole.ADMIN)
    start, end = as_aware(body.starts_at, team), as_aware(body.ends_at, team)
    _validate(session, team, body.user_id, start, end, body.level)
    shift = Shift(team_id=team.id, user_id=body.user_id, starts_at=start, ends_at=end, level=body.level,
                  note=body.note or None, created_by_id=user.id)
    session.add(shift)
    session.commit()
    session.refresh(shift)
    log.info("shift_created", extra={"team_id": team.id, "shift_id": shift.id, "by": user.id})
    return shift_out(shift)


def _get_shift(session: Session, team: Team, shift_id: int) -> Shift:
    shift = session.scalar(select(Shift).where(Shift.id == shift_id, Shift.team_id == team.id))
    if shift is None:
        raise HTTPException(404, "Vardiya bulunamadı")
    return shift


@router.get("/shifts/{shift_id}", response_model=ShiftOut)
def get_shift(slug: str, shift_id: int, user: CurrentUser, session: SessionDep) -> ShiftOut:
    team, _ = team_access(session, slug, user)
    return shift_out(_get_shift(session, team, shift_id))


@router.patch("/shifts/{shift_id}", response_model=ShiftOut)
def update_shift(slug: str, shift_id: int, body: ShiftUpdate, user: CurrentUser, session: SessionDep) -> ShiftOut:
    team, _ = team_access(session, slug, user, TeamRole.ADMIN)
    shift = _get_shift(session, team, shift_id)
    user_id = body.user_id if body.user_id is not None else shift.user_id
    start = as_aware(body.starts_at, team) if body.starts_at else shift.starts_at
    end = as_aware(body.ends_at, team) if body.ends_at else shift.ends_at
    level = body.level if body.level is not None else shift.level
    _validate(session, team, user_id, start, end, level, exclude_id=shift.id)
    shift.user_id, shift.starts_at, shift.ends_at, shift.level = user_id, start, end, level
    if body.note is not None:
        shift.note = body.note or None
    session.commit()
    session.refresh(shift)
    log.info("shift_updated", extra={"team_id": team.id, "shift_id": shift.id, "by": user.id})
    return shift_out(shift)


@router.delete("/shifts/{shift_id}", status_code=204)
def delete_shift(slug: str, shift_id: int, user: CurrentUser, session: SessionDep) -> Response:
    team, _ = team_access(session, slug, user, TeamRole.ADMIN)
    shift = _get_shift(session, team, shift_id)
    session.delete(shift)
    session.commit()
    log.info("shift_deleted", extra={"team_id": team.id, "shift_id": shift_id, "by": user.id})
    return Response(status_code=204)
