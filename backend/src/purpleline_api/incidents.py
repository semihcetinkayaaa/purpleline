"""Arıza süreçleri.

Bir arıza (Incident): başlık, önem (SEV1-3), durum (açık → inceleniyor → çözüldü → kapandı), arıza yöneticisi,
katılımcılar, zaman çizelgesi, bağlı alarmlar ve kapanış raporu (kök neden, çözüm, kalıcı önlemler).

Kriz hattı: katılımcıları SERA telefonla arar, arızayı anlatır, kabul edeni Twilio konferansına (kriz hattı)
bağlar. SERA her gelişmeyi (aranıyor, katıldı, ayrıldı, gelemiyor, ulaşılamadı) katılımcıya özel gizli bir
adrese bildirir: POST /api/v1/incident-callbacks/{anahtar}. Bu adres yalnızca o arama için SERA'ya verilir.

Web (ekip üyeleri; silme yalnızca yönetici):
    GET    /teams/{slug}/incidents?durum                     liste + durum sayıları
    POST   /teams/{slug}/incidents                           arıza aç (isteğe bağlı alarm_id ile)
    GET    /teams/{slug}/incidents/{id}                      ayrıntı
    PATCH  /teams/{slug}/incidents/{id}                      başlık, önem, durum, yönetici, özet, kapanış raporu
    DELETE /teams/{slug}/incidents/{id}                      (yönetici)
    POST   /teams/{slug}/incidents/{id}/notes                zaman çizelgesine not
    POST   /teams/{slug}/incidents/{id}/participants         katılımcı ekle
    DELETE /teams/{slug}/incidents/{id}/participants/{pid}   katılımcı çıkar
    POST   /teams/{slug}/incidents/{id}/alarms/{alarm_id}    alarm bağla   (DELETE: ayır)
    POST   /teams/{slug}/incidents/{id}/call                 katılımcıları SERA ile kriz hattına çağır
    POST   /teams/{slug}/incidents/{id}/participants/{pid}/bridge   hattaki kişiyi sessize al / çıkar
"""

import hashlib
import logging
import re
import secrets
from datetime import UTC, datetime
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from purpleline_api.auth import CurrentUser
from purpleline_api.config import settings
from purpleline_api.db import get_session
from purpleline_api.models import (
    Alarm,
    Incident,
    IncidentEvent,
    IncidentParticipant,
    IncidentSeverity,
    IncidentStatus,
    Membership,
    ParticipantStatus,
    Team,
    TeamRole,
    User,
)
from purpleline_api.teams import team_access

log = logging.getLogger("purpleline_api.incidents")
SessionDep = Annotated[Session, Depends(get_session)]

web = APIRouter(prefix="/teams/{slug}/incidents", tags=["arıza süreçleri"])
callbacks = APIRouter(prefix="/api/v1/incident-callbacks", tags=["entegrasyon: SERA kriz hattı"])

MAX_PARTICIPANTS = 30
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=10000)]

STATUS_LABEL = {
    IncidentStatus.OPEN: "Açık",
    IncidentStatus.INVESTIGATING: "İnceleniyor",
    IncidentStatus.RESOLVED: "Çözüldü",
    IncidentStatus.CLOSED: "Kapandı",
}
SEVERITY_LABEL = {IncidentSeverity.SEV1: "SEV1", IncidentSeverity.SEV2: "SEV2", IncidentSeverity.SEV3: "SEV3"}
SEVERITY_SPOKEN = {IncidentSeverity.SEV1: "kritik", IncidentSeverity.SEV2: "yüksek önemli", IncidentSeverity.SEV3: "düşük önemli"}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _clip(text: str | None, n: int) -> str | None:
    if text is None:
        return None
    text = text.strip()
    return text[:n] if text else None


def _mask(phone: str | None) -> str | None:
    return phone[:4] + "*" * max(len(phone) - 6, 0) + phone[-2:] if phone else None


# --------------------------------------------------------------------------- şemalar


class PersonRef(BaseModel):
    id: int
    name: str


class ParticipantOut(BaseModel):
    id: int
    user_id: int
    name: str
    phone: str | None  # maskeli
    has_phone: bool
    role: str | None
    status: ParticipantStatus
    note: str | None
    muted: bool
    called_at: datetime | None
    joined_at: datetime | None
    left_at: datetime | None


class EventOut(BaseModel):
    id: int
    kind: str
    text: str
    actor: str | None
    at: datetime


class LinkedAlarm(BaseModel):
    id: int
    name: str
    severity: str
    status: str
    started_at: datetime


class IncidentOut(BaseModel):
    id: int
    title: str
    severity: IncidentSeverity
    status: IncidentStatus
    summary: str | None
    commander: PersonRef | None
    started_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None
    participant_count: int
    joined_count: int
    alarm_count: int


class IncidentDetail(IncidentOut):
    root_cause: str | None
    resolution: str | None
    follow_ups: str | None
    participants: list[ParticipantOut]
    events: list[EventOut]
    alarms: list[LinkedAlarm]
    bridge_available: bool  # SERA bağlantısı ayarlı mı (kriz hattı kullanılabilir mi)


class IncidentPage(BaseModel):
    items: list[IncidentOut]
    total: int
    counts: dict[str, int]


class IncidentIn(BaseModel):
    title: Title | None = None  # alarmdan açılırsa boş bırakılabilir (alarm adı kullanılır)
    severity: IncidentSeverity = IncidentSeverity.SEV2
    summary: LongText | None = None
    alarm_id: int | None = None
    commander_id: int | None = None  # boşsa açan kişi


class IncidentPatch(BaseModel):
    title: Title | None = None
    severity: IncidentSeverity | None = None
    status: IncidentStatus | None = None
    summary: LongText | None = None
    commander_id: int | None = None
    root_cause: LongText | None = None
    resolution: LongText | None = None
    follow_ups: LongText | None = None


class NoteIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ParticipantIn(BaseModel):
    user_id: int
    role: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None


class CallIn(BaseModel):
    participant_ids: list[int] | None = None  # boşsa: henüz hatta olmayan herkes
    direct: bool = False  # True: SERA konuşmadan doğrudan hatta bağlar (yalnızca kendiniz için)


class BridgeIn(BaseModel):
    action: Literal["mute", "unmute", "remove"]


class CallbackIn(BaseModel):
    olay: Literal["araniyor", "katildi", "ayrildi", "gelemiyor", "ulasilamadi"]
    not_: str | None = Field(default=None, alias="not", max_length=1000)
    gorusme_id: str | None = Field(default=None, max_length=64)


# --------------------------------------------------------------------------- yardımcılar


def _participant_out(p: IncidentParticipant) -> ParticipantOut:
    return ParticipantOut(
        id=p.id, user_id=p.user_id, name=p.user.name, phone=_mask(p.user.phone), has_phone=bool(p.user.phone),
        role=p.role, status=p.status, note=p.note, muted=p.muted,
        called_at=p.called_at, joined_at=p.joined_at, left_at=p.left_at,
    )


def _incident_out(i: Incident) -> IncidentOut:
    return IncidentOut(
        id=i.id, title=i.title, severity=i.severity, status=i.status, summary=i.summary,
        commander=PersonRef(id=i.commander.id, name=i.commander.name) if i.commander else None,
        started_at=i.started_at, resolved_at=i.resolved_at, closed_at=i.closed_at,
        participant_count=len(i.participants),
        joined_count=sum(1 for p in i.participants if p.status == ParticipantStatus.JOINED),
        alarm_count=len(i.alarms),
    )


def _detail(i: Incident) -> IncidentDetail:
    return IncidentDetail(
        **_incident_out(i).model_dump(),
        root_cause=i.root_cause, resolution=i.resolution, follow_ups=i.follow_ups,
        participants=[_participant_out(p) for p in i.participants],
        events=[EventOut(id=e.id, kind=e.kind, text=e.text, actor=e.actor, at=e.at) for e in reversed(i.events)],
        alarms=[LinkedAlarm(id=a.id, name=a.name, severity=a.severity, status=a.status.value, started_at=a.started_at)
                for a in i.alarms],
        bridge_available=bool(settings.sera_url and settings.sera_api_token and settings.public_api_url),
    )


def _options():
    return (
        selectinload(Incident.participants).selectinload(IncidentParticipant.user),
        selectinload(Incident.events),
        selectinload(Incident.alarms),
        selectinload(Incident.commander),
    )


def _load(session: Session, team: Team, incident_id: int) -> Incident:
    i = session.scalar(select(Incident).options(*_options()).where(Incident.id == incident_id, Incident.team_id == team.id))
    if i is None:
        raise HTTPException(404, "Arıza bulunamadı")
    return i


def _reload(session: Session, team: Team, incident_id: int) -> IncidentDetail:
    session.expire_all()
    return _detail(_load(session, team, incident_id))


def _member(session: Session, team: Team, user_id: int) -> User:
    u = session.scalar(select(User).join(Membership).where(Membership.team_id == team.id, User.id == user_id))
    if u is None:
        raise HTTPException(400, "Bu kişi ekipte değil")
    return u


def _event(i: Incident, kind: str, text: str, actor: str | None) -> None:
    i.events.append(IncidentEvent(kind=kind, text=text[:2000], actor=actor))


def _set_status(i: Incident, status: IncidentStatus, actor: str) -> None:
    if i.status == status:
        return
    now = datetime.now(UTC)
    if status in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED) and i.resolved_at is None:
        i.resolved_at = now
    if status == IncidentStatus.CLOSED:
        i.closed_at = now
    if status in (IncidentStatus.OPEN, IncidentStatus.INVESTIGATING):  # yeniden açıldı
        i.resolved_at = None
        i.closed_at = None
    _event(i, "status", f"Durum: {STATUS_LABEL[i.status]} → {STATUS_LABEL[status]}", actor)
    i.status = status


def _bridge_room(i: Incident) -> str:
    return f"pl-{i.team_id}-{i.id}"


def _sera(method: str, path: str, json: dict) -> dict:
    """SERA API'sine istek (Bearer SERA_API_TOKEN). Hata olursa anlaşılır bir HTTPException."""
    if not (settings.sera_url and settings.sera_api_token and settings.public_api_url):
        raise HTTPException(503, "Kriz hattı ayarlı değil (SERA_URL, SERA_API_TOKEN, PUBLIC_API_URL)")
    try:
        r = httpx.request(method, settings.sera_url.rstrip("/") + path, json=json, timeout=20,
                          headers={"Authorization": f"Bearer {settings.sera_api_token}"})
    except httpx.HTTPError as e:
        log.warning("sera_unreachable", extra={"error": str(e)[:200]})
        raise HTTPException(502, "SERA'ya ulaşılamadı") from e
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = None
        raise HTTPException(502, f"SERA isteği reddetti: {detail or r.status_code}")
    return r.json() if r.content else {}


# --------------------------------------------------------------------------- web: arıza kaydı


@web.get("", response_model=IncidentPage)
def list_incidents(
    slug: str, user: CurrentUser, session: SessionDep,
    durum: Literal["aktif", "hepsi", "open", "investigating", "resolved", "closed"] = "aktif",
    limit: Annotated[int, Query(ge=1, le=100)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
) -> IncidentPage:
    team, _ = team_access(session, slug, user)
    q = select(Incident).options(*_options()).where(Incident.team_id == team.id)
    if durum == "aktif":
        q = q.where(Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING]))
    elif durum != "hepsi":
        q = q.where(Incident.status == durum)
    total = session.scalar(select(func.count()).select_from(q.subquery())) or 0
    items = session.scalars(q.order_by(Incident.started_at.desc(), Incident.id.desc()).limit(limit).offset(offset)).all()
    counts = dict(session.execute(select(Incident.status, func.count()).where(Incident.team_id == team.id)
                                  .group_by(Incident.status)).all())
    return IncidentPage(items=[_incident_out(i) for i in items], total=total,
                        counts={s.value: int(counts.get(s, 0)) for s in IncidentStatus})


def open_incident(session: Session, team: Team, *, title: str | None, severity: IncidentSeverity,
                  summary: str | None, alarm_id: int | None, commander: User | None,
                  created_by: User | None, actor: str) -> Incident:
    """Arıza açar (web ve MCP ortak). Yönetici varsa katılımcı listesine "Arıza yöneticisi" olarak eklenir."""
    alarm = None
    if alarm_id is not None:
        alarm = session.scalar(select(Alarm).where(Alarm.id == alarm_id, Alarm.team_id == team.id))
        if alarm is None:
            raise HTTPException(404, "Alarm bulunamadı")
    title = title or (alarm.name if alarm else None)
    if not title:
        raise HTTPException(422, "Başlık gerekli")
    i = Incident(
        team_id=team.id, title=title[:200], severity=severity,
        summary=_clip(summary, 10000) or (alarm.summary if alarm else None),
        commander_id=commander.id if commander else None, created_by_id=created_by.id if created_by else None,
        started_at=alarm.started_at if alarm else datetime.now(UTC),
    )
    session.add(i)
    _event(i, "created", f"Arıza açıldı ({SEVERITY_LABEL[i.severity]})" + (f": {alarm.name} alarmından" if alarm else ""),
           actor)
    if alarm:
        alarm.incident = i
    if commander:
        i.participants.append(IncidentParticipant(user_id=commander.id, role="Arıza yöneticisi"))
    session.commit()
    log.info("incident_created", extra={"team_id": team.id, "incident_id": i.id, "actor": actor})
    return i


@web.post("", response_model=IncidentDetail, status_code=201)
def create_incident(slug: str, body: IncidentIn, user: CurrentUser, session: SessionDep) -> IncidentDetail:
    team, _ = team_access(session, slug, user)
    commander = _member(session, team, body.commander_id) if body.commander_id else user
    i = open_incident(session, team, title=body.title, severity=body.severity, summary=body.summary,
                      alarm_id=body.alarm_id, commander=commander, created_by=user, actor=user.name)
    return _reload(session, team, i.id)


@web.get("/{incident_id}", response_model=IncidentDetail)
def get_incident(slug: str, incident_id: int, user: CurrentUser, session: SessionDep) -> IncidentDetail:
    team, _ = team_access(session, slug, user)
    return _detail(_load(session, team, incident_id))


@web.patch("/{incident_id}", response_model=IncidentDetail)
def update_incident(slug: str, incident_id: int, body: IncidentPatch, user: CurrentUser,
                    session: SessionDep) -> IncidentDetail:
    team, _ = team_access(session, slug, user)
    i = _load(session, team, incident_id)
    if body.title is not None and body.title != i.title:
        _event(i, "edit", f"Başlık: {body.title}", user.name)
        i.title = body.title
    if body.severity is not None and body.severity != i.severity:
        _event(i, "severity", f"Önem: {SEVERITY_LABEL[i.severity]} → {SEVERITY_LABEL[body.severity]}", user.name)
        i.severity = body.severity
    if body.commander_id is not None and body.commander_id != i.commander_id:
        c = _member(session, team, body.commander_id)
        i.commander_id = c.id
        _event(i, "commander", f"Arıza yöneticisi: {c.name}", user.name)
    for alan in ("summary", "root_cause", "resolution", "follow_ups"):
        deger = getattr(body, alan)
        if deger is not None:
            setattr(i, alan, _clip(deger, 10000))
    if body.status is not None:
        _set_status(i, body.status, user.name)
    session.commit()
    return _reload(session, team, i.id)


@web.delete("/{incident_id}", status_code=204)
def delete_incident(slug: str, incident_id: int, user: CurrentUser, session: SessionDep) -> Response:
    team, _ = team_access(session, slug, user, TeamRole.ADMIN)
    i = _load(session, team, incident_id)
    for a in i.alarms:
        a.incident_id = None
    session.delete(i)
    session.commit()
    log.info("incident_deleted", extra={"team_id": team.id, "incident_id": incident_id})
    return Response(status_code=204)


@web.post("/{incident_id}/notes", response_model=IncidentDetail, status_code=201)
def add_note(slug: str, incident_id: int, body: NoteIn, user: CurrentUser, session: SessionDep) -> IncidentDetail:
    team, _ = team_access(session, slug, user)
    i = _load(session, team, incident_id)
    _event(i, "note", body.text, user.name)
    session.commit()
    return _reload(session, team, i.id)


@web.post("/{incident_id}/alarms/{alarm_id}", response_model=IncidentDetail)
def link_alarm(slug: str, incident_id: int, alarm_id: int, user: CurrentUser, session: SessionDep) -> IncidentDetail:
    team, _ = team_access(session, slug, user)
    i = _load(session, team, incident_id)
    a = session.scalar(select(Alarm).where(Alarm.id == alarm_id, Alarm.team_id == team.id))
    if a is None:
        raise HTTPException(404, "Alarm bulunamadı")
    if a.incident_id != i.id:
        a.incident_id = i.id
        _event(i, "alarm", f"Alarm bağlandı: {a.name}", user.name)
        session.commit()
    return _reload(session, team, i.id)


@web.delete("/{incident_id}/alarms/{alarm_id}", response_model=IncidentDetail)
def unlink_alarm(slug: str, incident_id: int, alarm_id: int, user: CurrentUser, session: SessionDep) -> IncidentDetail:
    team, _ = team_access(session, slug, user)
    i = _load(session, team, incident_id)
    a = session.scalar(select(Alarm).where(Alarm.id == alarm_id, Alarm.incident_id == i.id))
    if a is not None:
        a.incident_id = None
        _event(i, "alarm", f"Alarm ayrıldı: {a.name}", user.name)
        session.commit()
    return _reload(session, team, i.id)


# --------------------------------------------------------------------------- web: katılımcılar


@web.post("/{incident_id}/participants", response_model=IncidentDetail, status_code=201)
def add_participant(slug: str, incident_id: int, body: ParticipantIn, user: CurrentUser,
                    session: SessionDep) -> IncidentDetail:
    team, _ = team_access(session, slug, user)
    i = _load(session, team, incident_id)
    u = _member(session, team, body.user_id)
    if any(p.user_id == u.id for p in i.participants):
        raise HTTPException(409, f"{u.name} zaten katılımcı")
    if len(i.participants) >= MAX_PARTICIPANTS:
        raise HTTPException(400, f"En fazla {MAX_PARTICIPANTS} katılımcı eklenebilir")
    i.participants.append(IncidentParticipant(user_id=u.id, role=_clip(body.role, 60)))
    _event(i, "participant", f"Katılımcı eklendi: {u.name}" + (f" ({body.role})" if body.role else ""), user.name)
    session.commit()
    return _reload(session, team, i.id)


@web.delete("/{incident_id}/participants/{pid}", response_model=IncidentDetail)
def remove_participant(slug: str, incident_id: int, pid: int, user: CurrentUser, session: SessionDep) -> IncidentDetail:
    team, _ = team_access(session, slug, user)
    i = _load(session, team, incident_id)
    p = next((x for x in i.participants if x.id == pid), None)
    if p is None:
        raise HTTPException(404, "Katılımcı bulunamadı")
    if p.status in (ParticipantStatus.CALLING, ParticipantStatus.JOINED):
        raise HTTPException(409, "Aranan ya da hatta olan kişi çıkarılamaz; önce hattan çıkarın")
    i.participants.remove(p)
    _event(i, "participant", f"Katılımcı çıkarıldı: {p.user.name}", user.name)
    session.commit()
    return _reload(session, team, i.id)


# --------------------------------------------------------------------------- kriz hattı (SERA)


@web.post("/{incident_id}/call", response_model=IncidentDetail)
def call_participants(slug: str, incident_id: int, body: CallIn, user: CurrentUser,
                      session: SessionDep) -> IncidentDetail:
    """Seçilen katılımcıları SERA ile kriz hattına çağırır (her biri ayrı telefon araması)."""
    team, _ = team_access(session, slug, user)
    i = _load(session, team, incident_id)
    if i.status == IncidentStatus.CLOSED:
        raise HTTPException(409, "Kapalı arıza için kriz hattı açılamaz")
    if body.participant_ids is None:
        hedef = [p for p in i.participants if p.status not in (ParticipantStatus.JOINED, ParticipantStatus.CALLING)]
    else:
        istenen = set(body.participant_ids)
        hedef = [p for p in i.participants if p.id in istenen]
        if len(hedef) != len(istenen):
            raise HTTPException(404, "Katılımcı bulunamadı")
    if body.direct and any(p.user_id != user.id for p in hedef):
        raise HTTPException(403, "Doğrudan bağlama yalnızca kendiniz için kullanılabilir")
    call_to_bridge(session, i, hedef, direct=body.direct, actor=user.name)
    return _reload(session, team, i.id)


def call_to_bridge(session: Session, i: Incident, hedef: list[IncidentParticipant], *, direct: bool, actor: str) -> None:
    """Katılımcıları SERA ile kriz hattına çağırır (web ve MCP ortak). Sonuçları katılımcılara ve zaman
    çizelgesine yazar; telefonu olmayan ya da SERA'nın reddettiği kişi "ulaşılamadı" olur."""
    hedef = [p for p in hedef if p.status not in (ParticipantStatus.JOINED, ParticipantStatus.CALLING)]
    if not hedef:
        raise HTTPException(409, "Çağrılacak kimse yok (herkes zaten hatta ya da aranıyor)")
    commander = i.commander.name if i.commander else actor
    for p in hedef:
        if not p.user.phone:
            p.status, p.note = ParticipantStatus.UNREACHED, "Telefon numarası yok (Profil)"
            _event(i, "call", f"{p.user.name} aranamadı: telefon numarası yok", "SERA")
            continue
        anahtar = secrets.token_urlsafe(32)
        istek = {
            "telefon": p.user.phone,
            "kisi_adi": p.user.name.split(" ")[0],
            "oda": _bridge_room(i),
            "dogrudan": direct,
            "kriz": {
                "baslik": i.title,
                "onem": SEVERITY_SPOKEN[i.severity],
                "ozet": (i.summary or "")[:800],
                "yonetici": commander,
                "rol": p.role or "",
            },
            "geri_bildirim_url": f"{settings.public_api_url.rstrip('/')}/api/v1/incident-callbacks/{anahtar}",
            **({"agent_id": settings.sera_agent_id} if settings.sera_agent_id else {}),
            **({"kanal_id": settings.sera_kanal_id} if settings.sera_kanal_id else {}),
        }
        try:
            sonuc = _sera("POST", "/api/v1/kriz/davetler", istek)
        except HTTPException as e:
            p.status, p.note = ParticipantStatus.UNREACHED, str(e.detail)[:300]
            _event(i, "call", f"{p.user.name} aranamadı: {e.detail}", "SERA")
            continue
        p.callback_hash = _hash(anahtar)
        p.call_id = str(sonuc.get("gorusme_id") or "")[:64] or None
        p.status, p.note, p.muted = ParticipantStatus.CALLING, None, False
        p.called_at = datetime.now(UTC)
        _event(i, "call", f"SERA {p.user.name} kişisini kriz hattına çağırıyor"
               + (" (doğrudan bağlantı)" if direct else ""), actor)
    if i.status == IncidentStatus.OPEN:
        _set_status(i, IncidentStatus.INVESTIGATING, actor)
    session.commit()


@web.post("/{incident_id}/participants/{pid}/bridge", response_model=IncidentDetail)
def bridge_control(slug: str, incident_id: int, pid: int, body: BridgeIn, user: CurrentUser,
                   session: SessionDep) -> IncidentDetail:
    """Kriz hattındaki kişiyi sessize al, sesini aç ya da hattan çıkar."""
    team, _ = team_access(session, slug, user)
    i = _load(session, team, incident_id)
    p = next((x for x in i.participants if x.id == pid), None)
    if p is None:
        raise HTTPException(404, "Katılımcı bulunamadı")
    if p.status != ParticipantStatus.JOINED or not p.call_id:
        raise HTTPException(409, f"{p.user.name} şu an hatta değil")
    _sera("POST", f"/api/v1/kriz/katilimcilar/{p.call_id}", {"islem": {"mute": "sessiz", "unmute": "sesli",
                                                                       "remove": "cikar"}[body.action]})
    if body.action == "remove":
        _event(i, "left", f"{p.user.name} hattan çıkarıldı", user.name)
    else:
        p.muted = body.action == "mute"
        _event(i, "mute", f"{p.user.name} {'sessize alındı' if p.muted else 'sesi açıldı'}", user.name)
    session.commit()
    return _reload(session, team, i.id)


# --------------------------------------------------------------------------- SERA geri bildirimi


_OLAY = {
    "araniyor": (ParticipantStatus.CALLING, "call", "{ad} aranıyor"),
    "katildi": (ParticipantStatus.JOINED, "joined", "{ad} kriz hattına katıldı"),
    "ayrildi": (ParticipantStatus.LEFT, "left", "{ad} kriz hattından ayrıldı"),
    "gelemiyor": (ParticipantStatus.DECLINED, "declined", "{ad} katılamıyor"),
    "ulasilamadi": (ParticipantStatus.UNREACHED, "unreached", "{ad} kişisine ulaşılamadı"),
}


@callbacks.post("/{token}", status_code=204)
def sera_callback(token: str, body: CallbackIn, session: SessionDep) -> Response:
    """SERA'nın bir katılımcının kriz hattı durumunu bildirdiği gizli adres (yalnızca o arama için)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", token):
        raise HTTPException(404, "Bulunamadı")
    p = session.scalar(select(IncidentParticipant).options(selectinload(IncidentParticipant.user),
                                                           selectinload(IncidentParticipant.incident)
                                                           .selectinload(Incident.events))
                       .where(IncidentParticipant.callback_hash == _hash(token)))
    if p is None:
        raise HTTPException(404, "Bulunamadı")
    yeni, tur, metin = _OLAY[body.olay]
    # Geç gelen bildirim hatta olan birini geri götürmesin (ör. katıldıktan sonra "ulaşılamadı")
    if p.status == ParticipantStatus.JOINED and yeni in (ParticipantStatus.CALLING, ParticipantStatus.UNREACHED,
                                                         ParticipantStatus.DECLINED):
        return Response(status_code=204)
    if p.status == yeni and body.olay != "ayrildi":
        return Response(status_code=204)
    now = datetime.now(UTC)
    p.status = yeni
    if yeni == ParticipantStatus.JOINED:
        p.joined_at, p.left_at, p.note = now, None, None
    elif yeni == ParticipantStatus.LEFT:
        p.left_at = now
    if body.not_:
        p.note = _clip(body.not_, 300)
    _event(p.incident, tur, metin.format(ad=p.user.name) + (f": {body.not_.strip()}" if body.not_ else ""), "SERA")
    session.commit()
    log.info("incident_callback", extra={"incident_id": p.incident_id, "olay": body.olay})
    return Response(status_code=204)
