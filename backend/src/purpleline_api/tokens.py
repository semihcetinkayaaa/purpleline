"""Ekip entegrasyon anahtarlarının yönetimi (web arayüzünden, sadece ekip yöneticileri).

Anahtarlar varsayılan olarak sadece okur. Yazma izinleri ayrı ayrı açılır:
- "alarm geçmişi yazabilir" (n8n alarm akışı)
- "nöbet yönetebilir" ve "arıza yönetebilir" (Purpleline MCP: sesli asistan / yapay zekâ istemcileri)

Anahtar biçimi: "pl_" + 43 rastgele karakter. Sadece oluşturulduğu anda bir kez gösterilir;
veritabanında SHA-256 özeti tutulur. İptal edilen anahtar hemen geçersiz olur.
"""

import logging
import secrets
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from purpleline_api.auth import CurrentUser, hash_token
from purpleline_api.db import get_session
from purpleline_api.models import ApiToken, TeamRole
from purpleline_api.teams import team_access

router = APIRouter(prefix="/teams/{slug}/tokens", tags=["entegrasyon anahtarları"])
log = logging.getLogger("purpleline_api.tokens")
SessionDep = Annotated[Session, Depends(get_session)]

MAX_ACTIVE_TOKENS = 10
TokenName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


class TokenIn(BaseModel):
    name: TokenName  # ör. "n8n alarm akışı", "ElevenLabs agent"
    can_write_alarms: bool = False  # alarm geçmişine kayıt ekleyebilsin mi (n8n için)
    can_manage_shifts: bool = False  # MCP: nöbet değiştirebilir / ekleyebilir
    can_manage_incidents: bool = False  # MCP: arıza açar, günceller, kriz hattına çağırır


class TokenUpdate(BaseModel):
    can_write_alarms: bool | None = None
    can_manage_shifts: bool | None = None
    can_manage_incidents: bool | None = None


class TokenOut(BaseModel):
    id: int
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    revoked: bool
    can_write_alarms: bool
    can_manage_shifts: bool
    can_manage_incidents: bool


class TokenCreated(TokenOut):
    token: str  # SADECE bu cevapta görünür


def _out(t: ApiToken) -> TokenOut:
    return TokenOut(id=t.id, name=t.name, prefix=t.prefix, created_at=t.created_at,
                    last_used_at=t.last_used_at, revoked=t.revoked_at is not None, can_write_alarms=t.can_write_alarms,
                    can_manage_shifts=t.can_manage_shifts, can_manage_incidents=t.can_manage_incidents)


@router.get("", response_model=list[TokenOut])
def list_tokens(slug: str, user: CurrentUser, session: SessionDep) -> list[TokenOut]:
    team, _ = team_access(session, slug, user, TeamRole.ADMIN)
    rows = session.scalars(select(ApiToken).where(ApiToken.team_id == team.id)
                           .order_by(ApiToken.revoked_at.is_not(None), ApiToken.created_at.desc())).all()
    return [_out(t) for t in rows]


@router.post("", response_model=TokenCreated, status_code=201)
def create_token(slug: str, body: TokenIn, user: CurrentUser, session: SessionDep) -> TokenCreated:
    team, _ = team_access(session, slug, user, TeamRole.ADMIN)
    active = session.scalar(select(func.count()).select_from(ApiToken)
                            .where(ApiToken.team_id == team.id, ApiToken.revoked_at.is_(None))) or 0
    if active >= MAX_ACTIVE_TOKENS:
        raise HTTPException(400, f"Bir ekipte en fazla {MAX_ACTIVE_TOKENS} aktif anahtar olabilir; kullanılmayanları iptal edin")
    token = "pl_" + secrets.token_urlsafe(32)
    t = ApiToken(team_id=team.id, name=body.name, token_hash=hash_token(token), prefix=token[:7],
                 created_by_id=user.id, can_write_alarms=body.can_write_alarms,
                 can_manage_shifts=body.can_manage_shifts, can_manage_incidents=body.can_manage_incidents)
    session.add(t)
    session.commit()
    session.refresh(t)
    log.info("api_token_created", extra={"team_id": team.id, "token_id": t.id, "by": user.id})
    return TokenCreated(**_out(t).model_dump(), token=token)


@router.patch("/{token_id}", response_model=TokenOut)
def update_token(slug: str, token_id: int, body: TokenUpdate, user: CurrentUser, session: SessionDep) -> TokenOut:
    team, _ = team_access(session, slug, user, TeamRole.ADMIN)
    t = session.scalar(select(ApiToken).where(ApiToken.id == token_id, ApiToken.team_id == team.id))
    if t is None or t.revoked_at is not None:
        raise HTTPException(404, "Anahtar bulunamadı")
    for alan in ("can_write_alarms", "can_manage_shifts", "can_manage_incidents"):
        if (deger := getattr(body, alan)) is not None:
            setattr(t, alan, deger)
    session.commit()
    log.info("api_token_updated", extra={"team_id": team.id, "token_id": t.id, "write": t.can_write_alarms,
                                         "shifts": t.can_manage_shifts, "incidents": t.can_manage_incidents,
                                         "by": user.id})
    return _out(t)


@router.delete("/{token_id}", status_code=204)
def revoke_token(slug: str, token_id: int, user: CurrentUser, session: SessionDep) -> Response:
    team, _ = team_access(session, slug, user, TeamRole.ADMIN)
    t = session.scalar(select(ApiToken).where(ApiToken.id == token_id, ApiToken.team_id == team.id))
    if t is None:
        raise HTTPException(404, "Anahtar bulunamadı")
    if t.revoked_at is None:
        t.revoked_at = datetime.now(UTC)
        session.commit()
        log.info("api_token_revoked", extra={"team_id": team.id, "token_id": t.id, "by": user.id})
    return Response(status_code=204)
