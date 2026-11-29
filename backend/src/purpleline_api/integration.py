"""Entegrasyon API'si (v1): n8n alarm akışı ve sesli agent (MCP) nöbetçi bilgisini buradan okur.

Kimlik doğrulama: ekibin entegrasyon anahtarı (pl_...), şu iki başlıktan biriyle:
    Authorization: Bearer pl_...
    X-Api-Key: pl_...
Anahtar tek bir ekibe bağlıdır; ekip adı adreste geçmez. Varsayılan olarak SADECE OKUR.
"Alarm geçmişi yazabilir" izni açık anahtarlar alarm geçmişine kayıt da ekleyebilir.

Uç noktalar:
    GET /api/v1/oncall            Şu an (ya da ?at=...) birincil ve yedek nöbetçi, telefonlarıyla
    GET /api/v1/shifts?start&end  Bir aralıktaki vardiyalar (varsayılan: şimdiden 7 gün)
    GET /api/v1/gaps?start&end    Nöbetçisi olmayan aralıklar (varsayılan: şimdiden 7 gün, birincil)
    (alarm geçmişi uçları: purpleline_api/alarms.py)
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from purpleline_api import oncall
from purpleline_api.auth import bearer, hash_token
from purpleline_api.db import get_session
from purpleline_api.models import ApiToken, ShiftLevel, Team
from purpleline_api.shifts import GapOut, PersonOut, ShiftOut, as_aware, shift_out

router = APIRouter(prefix="/api/v1", tags=["entegrasyon"])
log = logging.getLogger("purpleline_api.integration")
SessionDep = Annotated[Session, Depends(get_session)]
MAX_RANGE = timedelta(days=31)


def get_token(
    session: SessionDep,
    authorization: Annotated[str | None, Header()] = None,
    x_api_key: Annotated[str | None, Header()] = None,
) -> ApiToken:
    raw = bearer(authorization) or (x_api_key or "").strip()
    if not raw.startswith("pl_") or not 20 <= len(raw) <= 100:
        raise HTTPException(401, "Geçerli bir entegrasyon anahtarı gerekli (Authorization: Bearer pl_... ya da X-Api-Key)")
    t = session.scalar(select(ApiToken).options(joinedload(ApiToken.team))
                       .where(ApiToken.token_hash == hash_token(raw), ApiToken.revoked_at.is_(None)))
    if t is None:
        log.warning("api_token_rejected")
        raise HTTPException(401, "Anahtar geçersiz ya da iptal edilmiş")
    now = datetime.now(UTC)
    if t.last_used_at is None or now - t.last_used_at > timedelta(minutes=1):  # her istekte yazmamak için
        t.last_used_at = now
        session.commit()
    return t


Token = Annotated[ApiToken, Depends(get_token)]


def get_token_team(token: Token) -> Team:
    return token.team


def get_writer_team(token: Token) -> Team:
    if not token.can_write_alarms:
        raise HTTPException(403, "Bu anahtarın alarm geçmişine yazma izni yok (Purpleline > Entegrasyon)")
    return token.team


TokenTeam = Annotated[Team, Depends(get_token_team)]
WriterTeam = Annotated[Team, Depends(get_writer_team)]


class TeamInfo(BaseModel):
    name: str
    slug: str
    timezone: str


class OnCallV1(BaseModel):
    team: TeamInfo
    at: datetime
    primary: ShiftOut | None
    secondary: ShiftOut | None
    # Takım lideri: nöbetçilere ulaşılamazsa aranacak kişi (ayarlanmamışsa boş)
    leader: PersonOut | None
    # Alarm akışı için kısayol: aranacak ilk kişi (birincil; telefonu yoksa yedek; o da yoksa takım lideri)
    call_name: str | None
    call_phone: str | None
    next: list[ShiftOut]


class ShiftsV1(BaseModel):
    team: TeamInfo
    start: datetime
    end: datetime
    shifts: list[ShiftOut]


class GapsV1(BaseModel):
    team: TeamInfo
    start: datetime
    end: datetime
    level: ShiftLevel
    gaps: list[GapOut]


def _team_info(team: Team) -> TeamInfo:
    return TeamInfo(name=team.name, slug=team.slug, timezone=team.timezone)


def _range(team: Team, start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
    s = as_aware(start, team) if start else datetime.now(UTC)
    e = as_aware(end, team) if end else s + timedelta(days=7)
    if e <= s:
        raise HTTPException(400, "end, start'tan sonra olmalı")
    if e - s > MAX_RANGE:
        raise HTTPException(400, "En fazla 31 günlük aralık sorgulanabilir")
    return s, e


@router.get("/oncall", response_model=OnCallV1)
def oncall_now(team: TokenTeam, session: SessionDep,
               at: Annotated[datetime | None, Query(description="ISO zaman; boşsa şimdi")] = None) -> OnCallV1:
    when = as_aware(at, team) if at else datetime.now(UTC)
    cur = oncall.on_call_at(session, team.id, when)
    p, s = cur[ShiftLevel.PRIMARY], cur[ShiftLevel.SECONDARY]
    first = next((x.user for x in (p, s) if x is not None and x.user.phone), None)
    if first is None and team.leader and team.leader.phone:  # nöbetçi yoksa ya da telefonsuzsa takım lideri
        first = team.leader
    return OnCallV1(
        team=_team_info(team), at=when,
        primary=shift_out(p) if p else None, secondary=shift_out(s) if s else None,
        leader=PersonOut(user_id=team.leader.id, name=team.leader.name, phone=team.leader.phone) if team.leader else None,
        call_name=first.name if first else None, call_phone=first.phone if first else None,
        next=[shift_out(x) for x in oncall.next_shifts(session, team.id, when, 3)],
    )


@router.get("/shifts", response_model=ShiftsV1)
def shifts(team: TokenTeam, session: SessionDep,
           start: Annotated[datetime | None, Query()] = None,
           end: Annotated[datetime | None, Query()] = None) -> ShiftsV1:
    s, e = _range(team, start, end)
    return ShiftsV1(team=_team_info(team), start=s, end=e,
                    shifts=[shift_out(x) for x in oncall.shifts_between(session, team.id, s, e)])


@router.get("/gaps", response_model=GapsV1)
def gaps(team: TokenTeam, session: SessionDep,
         start: Annotated[datetime | None, Query()] = None,
         end: Annotated[datetime | None, Query()] = None,
         level: ShiftLevel = ShiftLevel.PRIMARY) -> GapsV1:
    s, e = _range(team, start, end)
    return GapsV1(team=_team_info(team), start=s, end=e, level=level,
                  gaps=[GapOut(starts_at=g.starts_at, ends_at=g.ends_at)
                        for g in oncall.gaps(session, team.id, s, e, level)])
