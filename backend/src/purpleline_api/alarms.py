"""Alarm geçmişi.

n8n alarm akışı (yazma izinli entegrasyon anahtarıyla):
    POST /api/v1/alarms                 Alarm kaydı aç (aynı external_id tekrar gelirse aynı kayıt döner)
    POST /api/v1/alarms/{id}/calls      Bir görüşmenin sonucunu ve özetini ekle; alarmın durumu güncellenir
Okuma (her entegrasyon anahtarı, ör. sesli agent):
    GET  /api/v1/alarms                 Son alarmlar

Web arayüzü (ekip üyeleri):
    GET  /teams/{slug}/alarms?durum&sirala&limit&offset
    GET  /teams/{slug}/alarms/{id}
"""

import logging
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from purpleline_api.auth import CurrentUser
from purpleline_api.db import get_session
from purpleline_api.integration import TokenTeam, WriterTeam
from purpleline_api.models import Alarm, AlarmCall, AlarmStatus, CallOutcome, Team
from purpleline_api.teams import team_access

log = logging.getLogger("purpleline_api.alarms")
SessionDep = Annotated[Session, Depends(get_session)]

api = APIRouter(prefix="/api/v1/alarms", tags=["entegrasyon: alarm geçmişi"])
web = APIRouter(prefix="/teams/{slug}/alarms", tags=["alarm geçmişi"])

MAX_CALLS = 20
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _clip(text: str | None, n: int) -> str | None:
    if text is None:
        return None
    text = text.strip()
    return text[:n] if text else None


# --------------------------------------------------------------------------- şemalar


class AlarmIn(BaseModel):
    external_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    name: Short
    severity: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=20)] = "kritik"
    summary: str | None = Field(default=None, max_length=4000)
    started_at: datetime | None = None


class CallIn(BaseModel):
    seq: int = Field(ge=1, le=MAX_CALLS)
    person_name: Short
    role: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    outcome: CallOutcome
    reason: str | None = Field(default=None, max_length=1000)
    call_result: str | None = Field(default=None, max_length=20)
    duration_secs: int | None = Field(default=None, ge=0, le=24 * 3600)
    summary: str | None = Field(default=None, max_length=20000)
    conversation_id: str | None = Field(default=None, max_length=100)


class CallOut(BaseModel):
    seq: int
    person_name: str
    role: str
    outcome: CallOutcome
    reason: str | None
    call_result: str | None
    duration_secs: int | None
    summary: str | None
    called_at: datetime


class AlarmOut(BaseModel):
    id: int
    name: str
    severity: str
    summary: str | None
    status: AlarmStatus
    started_at: datetime
    acknowledged_by: str | None
    acknowledged_at: datetime | None
    call_count: int
    last_call: CallOut | None
    incident_id: int | None = None  # bağlı olduğu arıza (arıza süreçleri)


class AlarmDetail(AlarmOut):
    calls: list[CallOut]


class AlarmPage(BaseModel):
    items: list[AlarmOut]
    total: int
    counts: dict[str, int]  # durum -> adet (filtreden bağımsız)


def _call_out(c: AlarmCall) -> CallOut:
    return CallOut(seq=c.seq, person_name=c.person_name, role=c.role, outcome=c.outcome, reason=c.reason,
                   call_result=c.call_result, duration_secs=c.duration_secs, summary=c.summary, called_at=c.called_at)


def _alarm_out(a: Alarm) -> AlarmOut:
    return AlarmOut(id=a.id, name=a.name, severity=a.severity, summary=a.summary, status=a.status,
                    started_at=a.started_at, acknowledged_by=a.acknowledged_by, acknowledged_at=a.acknowledged_at,
                    call_count=len(a.calls), last_call=_call_out(a.calls[-1]) if a.calls else None,
                    incident_id=a.incident_id)


def _detail(a: Alarm) -> AlarmDetail:
    return AlarmDetail(**_alarm_out(a).model_dump(), calls=[_call_out(c) for c in a.calls])


def _load(session: Session, team: Team, alarm_id: int) -> Alarm:
    a = session.scalar(select(Alarm).options(selectinload(Alarm.calls))
                       .where(Alarm.id == alarm_id, Alarm.team_id == team.id))
    if a is None:
        raise HTTPException(404, "Alarm bulunamadı")
    return a


# --------------------------------------------------------------------------- entegrasyon (n8n, agent)


@api.post("", response_model=AlarmDetail, status_code=201)
def create_alarm(body: AlarmIn, team: WriterTeam, session: SessionDep) -> AlarmDetail:
    existing = session.scalar(select(Alarm.id).where(Alarm.team_id == team.id, Alarm.external_id == body.external_id))
    if existing:
        return _detail(_load(session, team, existing))
    a = Alarm(team_id=team.id, external_id=body.external_id, name=body.name, severity=body.severity or "kritik",
              summary=_clip(body.summary, 4000), started_at=body.started_at or datetime.now(UTC))
    session.add(a)
    try:
        session.commit()
    except IntegrityError:  # aynı anda iki istek
        session.rollback()
        existing = session.scalar(select(Alarm.id).where(Alarm.team_id == team.id, Alarm.external_id == body.external_id))
        return _detail(_load(session, team, existing))
    log.info("alarm_created", extra={"team_id": team.id, "alarm_id": a.id})
    return _detail(_load(session, team, a.id))


@api.post("/{alarm_id}/calls", response_model=AlarmDetail, status_code=201)
def add_call(alarm_id: int, body: CallIn, team: WriterTeam, session: SessionDep) -> AlarmDetail:
    a = _load(session, team, alarm_id)
    if any(c.seq == body.seq for c in a.calls):  # aynı görüşme tekrar gönderildi
        return _detail(a)
    if len(a.calls) >= MAX_CALLS:
        raise HTTPException(400, f"Bir alarm için en fazla {MAX_CALLS} görüşme kaydedilebilir")
    c = AlarmCall(alarm_id=a.id, seq=body.seq, person_name=body.person_name, role=body.role, outcome=body.outcome,
                  reason=_clip(body.reason, 300), call_result=_clip(body.call_result, 20),
                  duration_secs=body.duration_secs, summary=_clip(body.summary, 4000),
                  conversation_id=_clip(body.conversation_id, 100))
    session.add(c)
    if body.outcome == CallOutcome.ACKNOWLEDGED:
        a.status = AlarmStatus.ACKNOWLEDGED
        a.acknowledged_by = body.person_name
        a.acknowledged_at = datetime.now(UTC)
    elif body.outcome == CallOutcome.UNREACHED and a.status == AlarmStatus.CALLING:
        a.status = AlarmStatus.UNREACHED
    session.commit()
    session.expire(a)
    log.info("alarm_call_added", extra={"team_id": team.id, "alarm_id": a.id, "outcome": body.outcome.value})
    return _detail(_load(session, team, alarm_id))


@api.get("", response_model=list[AlarmOut])
def recent_alarms(team: TokenTeam, session: SessionDep,
                  limit: Annotated[int, Query(ge=1, le=50)] = 10) -> list[AlarmOut]:
    rows = session.scalars(select(Alarm).options(selectinload(Alarm.calls)).where(Alarm.team_id == team.id)
                           .order_by(Alarm.started_at.desc(), Alarm.id.desc()).limit(limit)).all()
    return [_alarm_out(a) for a in rows]


# --------------------------------------------------------------------------- web


SEVERITY_ORDER = case((Alarm.severity == "kritik", 0), (Alarm.severity == "uyari", 1), else_=2)


@web.get("", response_model=AlarmPage)
def list_alarms(
    slug: str,
    user: CurrentUser,
    session: SessionDep,
    durum: Literal["hepsi", "calling", "acknowledged", "unreached"] = "hepsi",
    sirala: Literal["yeni", "eski", "onem"] = "yeni",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AlarmPage:
    team, _ = team_access(session, slug, user)
    q = select(Alarm).options(selectinload(Alarm.calls)).where(Alarm.team_id == team.id)
    if durum != "hepsi":
        q = q.where(Alarm.status == durum)
    order = {
        "yeni": (Alarm.started_at.desc(), Alarm.id.desc()),
        "eski": (Alarm.started_at.asc(), Alarm.id.asc()),
        "onem": (SEVERITY_ORDER, Alarm.started_at.desc(), Alarm.id.desc()),
    }[sirala]
    total = session.scalar(select(func.count()).select_from(q.subquery())) or 0
    items = session.scalars(q.order_by(*order).limit(limit).offset(offset)).all()
    counts = dict(session.execute(select(Alarm.status, func.count()).where(Alarm.team_id == team.id)
                                  .group_by(Alarm.status)).all())
    return AlarmPage(items=[_alarm_out(a) for a in items], total=total,
                     counts={s.value: int(counts.get(s, 0)) for s in AlarmStatus})


@web.get("/{alarm_id}", response_model=AlarmDetail)
def get_alarm(slug: str, alarm_id: int, user: CurrentUser, session: SessionDep) -> AlarmDetail:
    team, _ = team_access(session, slug, user)
    return _detail(_load(session, team, alarm_id))
