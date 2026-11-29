"""Veritabanı tabloları.

Kullanıcı (User) → ekip üyeliği (Membership, rolüyle) → ekip (Team)
Ekip → vardiyalar (Shift: kim, ne zaman, birincil mi yedek mi)
Ekip → entegrasyon anahtarları (ApiToken: n8n ve sesli agent için, sadece okuma)
"""

import enum
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from purpleline_api.db import Base


class TeamRole(enum.StrEnum):
    OWNER = "owner"  # ekibi kuran; her şeyi yapar, rolleri değiştirir, ekibi silebilir
    ADMIN = "admin"  # üyeleri, vardiyaları ve entegrasyon anahtarlarını yönetir
    MEMBER = "member"  # ekibi ve nöbet takvimini görür


class ShiftLevel(enum.IntEnum):
    PRIMARY = 1  # birincil nöbetçi: alarmda ilk aranan
    SECONDARY = 2  # yedek nöbetçi: birincil ulaşılamazsa


def _str_enum(enum_cls: type[enum.StrEnum], name: str) -> Enum:
    # PostgreSQL'e özel ENUM yerine VARCHAR + CHECK: yeni değer eklemek kolay.
    return Enum(enum_cls, name=name, native_enum=False, length=20,
                values_callable=lambda e: [m.value for m in e], validate_strings=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)  # küçük harfe çevrilmiş
    name: Mapped[str] = mapped_column(String(200))
    # Nöbette aranacak telefon, uluslararası biçimde (+905551112233). Boş olabilir.
    phone: Mapped[str | None] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    failed_logins: Mapped[int] = mapped_column(default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    memberships: Mapped[list["Membership"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UserSession(Base):
    """Giriş oturumu. Anahtarın kendisi değil SHA-256 özeti saklanır."""

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    user: Mapped[User] = relationship()


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    slug: Mapped[str] = mapped_column(String(60), unique=True)  # adreste görünen kısa ad, ör. "bilet-ops"
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Istanbul", server_default="Europe/Istanbul")
    # Takım lideri: nöbetçilere ulaşılamazsa alarm akışının arayacağı kişi (ekip üyesi olmalı)
    leader_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    memberships: Mapped[list["Membership"]] = relationship(back_populates="team", cascade="all, delete-orphan")
    leader: Mapped["User | None"] = relationship(foreign_keys=[leader_id])


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("team_id", "user_id", name="team_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[TeamRole] = mapped_column(_str_enum(TeamRole, "team_role"), default=TeamRole.MEMBER)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    team: Mapped[Team] = relationship(back_populates="memberships")
    user: Mapped[User] = relationship(back_populates="memberships")


class Shift(Base):
    """Elle girilen nöbet vardiyası: [starts_at, ends_at) aralığında user_id nöbetçidir."""

    __tablename__ = "shifts"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="ends_after_starts"),
        CheckConstraint("level IN (1, 2)", name="level_valid"),
        Index("ix_shifts_team_level_time", "team_id", "level", "starts_at", "ends_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    level: Mapped[int] = mapped_column(SmallInteger, default=ShiftLevel.PRIMARY)
    note: Mapped[str | None] = mapped_column(String(200))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship(foreign_keys=[user_id])


class ApiToken(Base):
    """Ekibe özel, sadece okuma yetkili entegrasyon anahtarı (n8n, sesli agent/MCP).

    Anahtar sadece oluşturulduğu anda bir kez gösterilir; veritabanında SHA-256 özeti saklanır.
    """

    __tablename__ = "api_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(16))  # listede tanımak için ilk karakterler, ör. "pl_Ab3x"
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Varsayılan: sadece okur. Açıksa alarm geçmişine kayıt ekleyebilir (n8n alarm akışı için).
    can_write_alarms: Mapped[bool] = mapped_column(default=False, server_default="false")

    team: Mapped[Team] = relationship()


class AlarmStatus(enum.StrEnum):
    CALLING = "calling"  # nöbetçiler aranıyor
    ACKNOWLEDGED = "acknowledged"  # biri üstlendi / görüşüldü
    UNREACHED = "unreached"  # arama sırasındaki kimseye ulaşılamadı


class CallOutcome(enum.StrEnum):
    ACKNOWLEDGED = "acknowledged"  # alarmı üstlendi (ya da görüşüldü)
    ESCALATED = "escalated"  # ulaşılamadı / yedeği istedi -> sıradaki arandı
    UNREACHED = "unreached"  # ulaşılamadı ve sırada başka kimse yoktu


class Alarm(Base):
    """Ekibin alarm geçmişi: alarm akışının (n8n) açtığı kayıt ve yapılan aramalar."""

    __tablename__ = "alarms"
    __table_args__ = (
        UniqueConstraint("team_id", "external_id", name="team_external"),
        Index("ix_alarms_team_started", "team_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"))
    # Aynı alarm iki kez gönderilirse tek kayıt olsun (ör. n8n çalışma kimliği)
    external_id: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(20))  # kritik | uyari | bilgi
    summary: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # alarmın tetiklendiği an
    status: Mapped[AlarmStatus] = mapped_column(_str_enum(AlarmStatus, "alarm_status"), default=AlarmStatus.CALLING)
    acknowledged_by: Mapped[str | None] = mapped_column(String(200))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    calls: Mapped[list["AlarmCall"]] = relationship(
        back_populates="alarm", cascade="all, delete-orphan", order_by="AlarmCall.seq"
    )


class AlarmCall(Base):
    """Bir alarm için yapılan tek telefon görüşmesi ve sonucu."""

    __tablename__ = "alarm_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    alarm_id: Mapped[int] = mapped_column(ForeignKey("alarms.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(SmallInteger)  # arama sırası: 1, 2, 3...
    person_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(40))  # birincil nöbetçi, yedek nöbetçi, takım lideri...
    outcome: Mapped[CallOutcome] = mapped_column(_str_enum(CallOutcome, "call_outcome"))
    reason: Mapped[str | None] = mapped_column(String(300))  # ör. "telefonu açmadı", "alarmı üstlendi"
    call_result: Mapped[str | None] = mapped_column(String(20))  # answered | voicemail | busy | no_answer | failed
    duration_secs: Mapped[int | None]
    summary: Mapped[str | None] = mapped_column(Text)  # görüşme özeti (ElevenLabs)
    conversation_id: Mapped[str | None] = mapped_column(String(100))
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    alarm: Mapped[Alarm] = relationship(back_populates="calls")
