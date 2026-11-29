"""Ekipler ve üyelikler.

Görünürlük kuralı: herkes SADECE üyesi olduğu ekipleri görür. Üyesi olmadığı bir ekibe erişmeye
çalışana 404 döner (ekibin var olup olmadığı bile anlaşılmaz).

Roller: owner (kurucu) > admin (yönetici) > member (üye).
- Ekibi kuran owner olur. Ekipte her zaman tam bir owner vardır; owner ekipten çıkarılamaz.
- owner ve admin: üye ekler/çıkarır, vardiya ve entegrasyon anahtarlarını yönetir.
- Sadece owner: rolleri değiştirir, ekibi siler.
- Herkes kendi isteğiyle ekipten ayrılabilir (owner hariç).
"""

import logging
import re
from datetime import UTC, datetime
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from purpleline_api.auth import CurrentUser
from purpleline_api.config import settings
from purpleline_api.db import get_session
from purpleline_api.models import Membership, Shift, Team, TeamRole, User

router = APIRouter(prefix="/teams", tags=["ekipler"])
log = logging.getLogger("purpleline_api.teams")
SessionDep = Annotated[Session, Depends(get_session)]

ROLE_RANK = {TeamRole.MEMBER: 1, TeamRole.ADMIN: 2, TeamRole.OWNER: 3}
MAX_TEAMS_PER_USER = 20


# --------------------------------------------------------------------------- erişim kontrolü


def team_access(session: Session, slug: str, user: User, min_role: TeamRole = TeamRole.MEMBER) -> tuple[Team, Membership]:
    """Kullanıcı ekibin üyesiyse (ve rolü yetiyorsa) ekibi ve üyeliği döndürür.

    Üye değilse 404 (ekip yokmuş gibi), üye ama rolü yetmiyorsa 403.
    """
    row = session.execute(
        select(Team, Membership).join(Membership, Membership.team_id == Team.id)
        .where(Team.slug == slug, Membership.user_id == user.id)
    ).first()
    if row is None:
        raise HTTPException(404, "Ekip bulunamadı")
    team, membership = row
    if ROLE_RANK[membership.role] < ROLE_RANK[min_role]:
        raise HTTPException(403, "Bu işlem için ekipte yönetici olmanız gerekiyor")
    return team, membership


# --------------------------------------------------------------------------- şemalar

TeamName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_TR = str.maketrans("çğıöşüÇĞİIÖŞÜ", "cgiosuCGIIOSU")


def slugify(text: str) -> str:
    s = text.translate(_TR).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:50] or "ekip"


def _check_tz(tz: str) -> str:
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Geçersiz saat dilimi (ör. Europe/Istanbul)") from None
    return tz


class TeamIn(BaseModel):
    name: TeamName
    slug: str | None = None  # boşsa addan üretilir
    timezone: str | None = None

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip().lower()
        if not _SLUG_RE.match(v) or len(v) > 60:
            raise ValueError("Kısa ad sadece küçük harf, rakam ve tire içerebilir (ör. bilet-ops)")
        return v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        return _check_tz(v) if v else None


class TeamUpdate(BaseModel):
    name: TeamName | None = None
    timezone: str | None = None
    leader_user_id: int | None = None  # takım lideri (ekip üyesi olmalı)
    clear_leader: bool = False  # takım liderini kaldırmak için

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        return _check_tz(v) if v else None


class LeaderOut(BaseModel):
    user_id: int
    name: str
    phone: str | None


class TeamOut(BaseModel):
    id: int
    name: str
    slug: str
    timezone: str
    leader: LeaderOut | None
    my_role: TeamRole
    member_count: int
    created_at: datetime


class MemberOut(BaseModel):
    user_id: int
    name: str
    email: str
    phone: str | None
    role: TeamRole
    joined_at: datetime


class MemberIn(BaseModel):
    email: EmailStr
    role: TeamRole = TeamRole.MEMBER


class RoleIn(BaseModel):
    role: TeamRole


def _team_out(session: Session, team: Team, role: TeamRole) -> TeamOut:
    count = session.scalar(select(func.count()).select_from(Membership).where(Membership.team_id == team.id)) or 0
    leader = LeaderOut(user_id=team.leader.id, name=team.leader.name, phone=team.leader.phone) if team.leader else None
    return TeamOut(id=team.id, name=team.name, slug=team.slug, timezone=team.timezone, leader=leader, my_role=role,
                   member_count=count, created_at=team.created_at)


def _member_out(m: Membership) -> MemberOut:
    return MemberOut(user_id=m.user_id, name=m.user.name, email=m.user.email, phone=m.user.phone,
                     role=m.role, joined_at=m.created_at)


# --------------------------------------------------------------------------- ekipler


@router.get("", response_model=list[TeamOut])
def my_teams(user: CurrentUser, session: SessionDep) -> list[TeamOut]:
    rows = session.execute(
        select(Team, Membership.role).join(Membership, Membership.team_id == Team.id)
        .where(Membership.user_id == user.id).order_by(Team.name)
    ).all()
    return [_team_out(session, t, r) for t, r in rows]


@router.post("", response_model=TeamOut, status_code=201)
def create_team(body: TeamIn, user: CurrentUser, session: SessionDep) -> TeamOut:
    owned = session.scalar(select(func.count()).select_from(Membership).where(Membership.user_id == user.id)) or 0
    if owned >= MAX_TEAMS_PER_USER:
        raise HTTPException(400, f"En fazla {MAX_TEAMS_PER_USER} ekibe üye olabilirsiniz")
    base = body.slug or slugify(body.name)
    slug = base
    if body.slug is None:  # addan üretildiyse çakışmada sonuna sayı ekle
        n = 2
        while session.scalar(select(Team.id).where(Team.slug == slug)):
            slug = f"{base[:55]}-{n}"
            n += 1
    elif session.scalar(select(Team.id).where(Team.slug == slug)):
        raise HTTPException(409, "Bu kısa ad kullanılıyor, başka bir tane seçin")
    team = Team(name=body.name, slug=slug, timezone=body.timezone or settings.default_timezone)
    session.add(team)
    session.add(Membership(team=team, user_id=user.id, role=TeamRole.OWNER))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Bu kısa ad kullanılıyor, başka bir tane seçin") from None
    log.info("team_created", extra={"team_id": team.id, "user_id": user.id})
    return _team_out(session, team, TeamRole.OWNER)


@router.get("/{slug}", response_model=TeamOut)
def get_team(slug: str, user: CurrentUser, session: SessionDep) -> TeamOut:
    team, m = team_access(session, slug, user)
    return _team_out(session, team, m.role)


@router.patch("/{slug}", response_model=TeamOut)
def update_team(slug: str, body: TeamUpdate, user: CurrentUser, session: SessionDep) -> TeamOut:
    team, m = team_access(session, slug, user, TeamRole.ADMIN)
    if body.name is not None:
        team.name = body.name
    if body.timezone is not None:
        team.timezone = body.timezone
    if body.clear_leader:
        team.leader_id = None
    elif body.leader_user_id is not None:
        if not session.scalar(select(Membership.id).where(Membership.team_id == team.id,
                                                          Membership.user_id == body.leader_user_id)):
            raise HTTPException(400, "Takım lideri bu ekibin üyesi olmalı")
        team.leader_id = body.leader_user_id
    session.commit()
    session.refresh(team)
    return _team_out(session, team, m.role)


@router.delete("/{slug}", status_code=204)
def delete_team(slug: str, user: CurrentUser, session: SessionDep) -> Response:
    team, _ = team_access(session, slug, user, TeamRole.OWNER)
    session.delete(team)
    session.commit()
    log.info("team_deleted", extra={"team_id": team.id, "user_id": user.id})
    return Response(status_code=204)


# --------------------------------------------------------------------------- üyeler


@router.get("/{slug}/members", response_model=list[MemberOut])
def list_members(slug: str, user: CurrentUser, session: SessionDep) -> list[MemberOut]:
    team, _ = team_access(session, slug, user)
    ms = session.scalars(
        select(Membership).join(User).where(Membership.team_id == team.id).order_by(User.name)
    ).all()
    return [_member_out(m) for m in ms]


@router.post("/{slug}/members", response_model=MemberOut, status_code=201)
def add_member(slug: str, body: MemberIn, user: CurrentUser, session: SessionDep) -> MemberOut:
    team, me = team_access(session, slug, user, TeamRole.ADMIN)
    if body.role == TeamRole.OWNER:
        raise HTTPException(400, "Ekibin tek bir kurucusu olabilir")
    if body.role == TeamRole.ADMIN and me.role != TeamRole.OWNER:
        raise HTTPException(403, "Yönetici rolünü sadece ekip kurucusu verebilir")
    target = session.scalar(select(User).where(User.email == str(body.email).lower()))
    if target is None:
        raise HTTPException(404, "Bu e-postayla kayıtlı kullanıcı yok. Önce Purpleline'a kayıt olması gerekiyor.")
    if session.scalar(select(Membership.id).where(Membership.team_id == team.id, Membership.user_id == target.id)):
        raise HTTPException(409, "Bu kişi zaten ekipte")
    m = Membership(team_id=team.id, user_id=target.id, role=body.role)
    session.add(m)
    session.commit()
    session.refresh(m)
    log.info("member_added", extra={"team_id": team.id, "user_id": target.id, "by": user.id})
    return _member_out(m)


@router.patch("/{slug}/members/{user_id}", response_model=MemberOut)
def change_role(slug: str, user_id: int, body: RoleIn, user: CurrentUser, session: SessionDep) -> MemberOut:
    team, _ = team_access(session, slug, user, TeamRole.OWNER)
    m = session.scalar(select(Membership).where(Membership.team_id == team.id, Membership.user_id == user_id))
    if m is None:
        raise HTTPException(404, "Bu kişi ekipte değil")
    if m.role == TeamRole.OWNER or body.role == TeamRole.OWNER:
        raise HTTPException(400, "Kurucunun rolü değiştirilemez")
    m.role = body.role
    session.commit()
    return _member_out(m)


@router.delete("/{slug}/members/{user_id}", status_code=204)
def remove_member(slug: str, user_id: int, user: CurrentUser, session: SessionDep) -> Response:
    """Yönetici başkasını çıkarabilir; herkes kendisi ayrılabilir. Gelecekte vardiyası olan çıkarılamaz."""
    leaving_self = user_id == user.id
    team, me = team_access(session, slug, user, TeamRole.MEMBER if leaving_self else TeamRole.ADMIN)
    m = session.scalar(select(Membership).where(Membership.team_id == team.id, Membership.user_id == user_id))
    if m is None:
        raise HTTPException(404, "Bu kişi ekipte değil")
    if m.role == TeamRole.OWNER:
        raise HTTPException(400, "Ekip kurucusu ekipten çıkarılamaz")
    if m.role == TeamRole.ADMIN and not leaving_self and me.role != TeamRole.OWNER:
        raise HTTPException(403, "Bir yöneticiyi sadece ekip kurucusu çıkarabilir")
    upcoming = session.scalar(
        select(func.count()).select_from(Shift)
        .where(Shift.team_id == team.id, Shift.user_id == user_id, Shift.ends_at > datetime.now(UTC))
    ) or 0
    if upcoming:
        raise HTTPException(409, f"Bu kişinin {upcoming} aktif ya da gelecek vardiyası var. "
                                 "Önce vardiyaları başka birine aktarın ya da silin.")
    if team.leader_id == user_id:  # ekipten ayrılan kişi takım lideri olamaz
        team.leader_id = None
    session.delete(m)
    session.commit()
    log.info("member_removed", extra={"team_id": team.id, "user_id": user_id, "by": user.id})
    return Response(status_code=204)
