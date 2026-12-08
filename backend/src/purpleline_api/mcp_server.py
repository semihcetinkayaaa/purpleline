"""Purpleline MCP sunucusu: nöbet, alarm ve arıza süreçleri için yapay zekâ / sesli asistan araçları.

Adres: <Purpleline API>/mcp  (Streamable HTTP). Kimlik: ekibin entegrasyon anahtarı (pl_...):
    Authorization: Bearer pl_...   ya da   X-Api-Key: pl_...
Anahtar tek bir ekibe bağlıdır; araçlar yalnızca o ekibin verisini görür.

İzinler (Purpleline > Entegrasyon'da anahtar başına açılır):
- Okuma araçları her anahtara açık.
- "Nöbet yönetebilir": nobet_devret, nobet_ekle
- "Arıza yönetebilir": ariza_ac, ariza_durumu_degistir, arizaya_kisi_ekle, arizaya_not_ekle,
  kriz_hattina_cagir, kisiyi_ara

Değişiklik yapan araçlar iki adımlıdır: önce onaylandi=false ile çağrılır ve ne yapılacağını anlatan bir
özet döner; kullanıcı açıkça onaylarsa aynı araç onaylandi=true ile tekrar çağrılır. Telefon numaraları
cevaplarda hiç yer almaz. Her değişiklik "MCP · <anahtar adı>" olarak kayda geçer.
"""

import logging
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import anyio
from fastapi import HTTPException
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload
from starlette.responses import JSONResponse

from purpleline_api import incidents as inc
from purpleline_api import oncall
from purpleline_api.auth import bearer, hash_token
from purpleline_api.db import SessionLocal
from purpleline_api.models import (
    Alarm,
    AlarmStatus,
    ApiToken,
    Incident,
    IncidentParticipant,
    IncidentSeverity,
    IncidentStatus,
    Membership,
    ParticipantStatus,
    Shift,
    ShiftLevel,
    Team,
    User,
)
from purpleline_api.shifts import MIN_SHIFT, _validate

log = logging.getLogger("purpleline_api.mcp")

OKUMA = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
YAZMA = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
ARAMA = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=True)

mcp = MCPServer(
    name="purpleline",
    title="Purpleline nöbet ve arıza yönetimi",
    instructions=(
        "Purpleline: ekibin nöbet takvimi, alarm geçmişi ve arıza süreçleri. Cevaplar Türkçe ve sesli okunacak "
        "kadar kısadır. Okuma: nobetci_kim, nobet_takvimi, nobet_bosluklari, ekip_uyeleri, son_alarmlar, "
        "arizalar, ariza_detayi. Değişiklik (anahtarın izni varsa): nobet_devret, nobet_ekle, ariza_ac, "
        "ariza_durumu_degistir, arizaya_kisi_ekle, arizaya_not_ekle, kriz_hattina_cagir, kisiyi_ara. "
        "Değişiklik araçlarını önce onaylandi=false ile çağır, dönen özeti kullanıcıya oku ve açık onay al; "
        "onaylarsa aynı değerlerle onaylandi=true ile tekrar çağır. Kişileri adıyla belirt (ör. 'Burak'). "
        "Zamanları ekibin saatine göre 'YYYY-AA-GGTSS:DD' biçiminde ver; bugünün tarihini nobetci_kim söyler."
    ),
    version="1.0.0",
)


class Hata(Exception):
    """Kullanıcıya olduğu gibi söylenecek hata."""


# --------------------------------------------------------------------------- kimlik ve çalıştırma


def _anahtar_bul(session: Session, ham: str) -> ApiToken | None:
    if not ham.startswith("pl_") or not 20 <= len(ham) <= 100:
        return None
    return session.scalar(select(ApiToken).options(joinedload(ApiToken.team))
                          .where(ApiToken.token_hash == hash_token(ham), ApiToken.revoked_at.is_(None)))


def _ham_anahtar(basliklar: Any) -> str:
    if not basliklar:
        return ""
    return bearer(basliklar.get("authorization")) or (basliklar.get("x-api-key") or "").strip()


async def _calistir(ctx: Context, ad: str, izin: str | None, is_: Callable[[Session, ApiToken, Team], str]) -> str:
    """Aracı veritabanı oturumuyla ayrı iş parçacığında çalıştırır; izin denetler, hatayı okunur cümleye çevirir."""
    ham = _ham_anahtar(ctx.headers)
    basla = time.perf_counter()
    sonuc = "ok"

    def calis() -> str:
        with SessionLocal() as session:
            anahtar = _anahtar_bul(session, ham)
            if anahtar is None:
                raise Hata("Purpleline anahtarı geçersiz.")
            if izin and not getattr(anahtar, izin):
                ad_ = {"can_manage_shifts": "nöbet yönetme", "can_manage_incidents": "arıza yönetme"}[izin]
                raise Hata(f"Bu bağlantının {ad_} izni yok. Purpleline > Entegrasyon'da anahtara izin verilmeli.")
            now = datetime.now(UTC)
            if anahtar.last_used_at is None or now - anahtar.last_used_at > timedelta(minutes=1):
                anahtar.last_used_at = now
                session.commit()
            return is_(session, anahtar, anahtar.team)

    try:
        return await anyio.to_thread.run_sync(calis)
    except Hata as e:
        sonuc = "red"
        return str(e)
    except HTTPException as e:  # ortak iş kurallarından gelen anlaşılır hatalar
        sonuc = "red"
        return str(e.detail)
    except Exception:
        sonuc = "hata"
        log.exception("mcp_tool_error", extra={"tool": ad})
        return "Bu işlemi yaparken beklenmeyen bir sorun oldu."
    finally:
        log.info("mcp_tool_call", extra={"tool": ad, "sonuc": sonuc, "ms": int((time.perf_counter() - basla) * 1000)})


def _aktor(anahtar: ApiToken) -> str:
    return f"MCP · {anahtar.name}"[:200]


def _onay_iste(ozet: str) -> str:
    return (f"ONAY GEREKİYOR: {ozet} Bunu kullanıcıya oku ve açıkça onay iste. Onaylarsa aynı aracı aynı "
            "değerlerle onaylandi=true ile tekrar çağır; onaylamazsa hiçbir şey yapma.")


# --------------------------------------------------------------------------- yardımcılar

_AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
_GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
_SEVIYE = {"birincil": ShiftLevel.PRIMARY, "yedek": ShiftLevel.SECONDARY, "1": ShiftLevel.PRIMARY, "2": ShiftLevel.SECONDARY}
_SEVIYE_AD = {ShiftLevel.PRIMARY: "birincil", ShiftLevel.SECONDARY: "yedek"}
_DURUM_AD = {IncidentStatus.OPEN: "açık", IncidentStatus.INVESTIGATING: "inceleniyor",
             IncidentStatus.RESOLVED: "çözüldü", IncidentStatus.CLOSED: "kapandı"}
_DURUM = {"acik": IncidentStatus.OPEN, "açık": IncidentStatus.OPEN, "inceleniyor": IncidentStatus.INVESTIGATING,
          "cozuldu": IncidentStatus.RESOLVED, "çözüldü": IncidentStatus.RESOLVED, "kapandi": IncidentStatus.CLOSED,
          "kapandı": IncidentStatus.CLOSED, "kapat": IncidentStatus.CLOSED}
_KATILIM_AD = {ParticipantStatus.ADDED: "çağrılmadı", ParticipantStatus.CALLING: "aranıyor",
               ParticipantStatus.JOINED: "kriz hattında", ParticipantStatus.LEFT: "hattan ayrıldı",
               ParticipantStatus.DECLINED: "katılamıyor", ParticipantStatus.UNREACHED: "ulaşılamadı"}
_ALARM_AD = {AlarmStatus.CALLING: "aranıyor", AlarmStatus.ACKNOWLEDGED: "üstlenildi",
             AlarmStatus.UNREACHED: "kimseye ulaşılamadı"}


def _saat(dt: datetime, team: Team, tarihli: bool = True) -> str:
    y = dt.astimezone(ZoneInfo(team.timezone))
    s = f"{y:%H:%M}"
    return f"{y.day} {_AYLAR[y.month - 1]} {_GUNLER[y.weekday()]} {s}" if tarihli else s


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("İ", "i").replace("I", "ı").lower()).strip()


def _uyeler(session: Session, team: Team) -> list[User]:
    return list(session.scalars(select(User).join(Membership).where(Membership.team_id == team.id)
                                .order_by(User.name)).all())


def _kisi(session: Session, team: Team, ad: str) -> User:
    """Ekip üyesini adıyla bulur (tam ad, ad ya da soyad). Belirsizse hangi kişiler olduğunu söyler."""
    uyeler = _uyeler(session, team)
    q = _norm(ad)
    if not q:
        raise Hata("Kişinin adını söyleyin.")
    tam = [u for u in uyeler if _norm(u.name) == q]
    if len(tam) == 1:
        return tam[0]
    aday = [u for u in uyeler if q in _norm(u.name).split() or _norm(u.name).startswith(q)]
    if len(aday) == 1:
        return aday[0]
    if not aday:
        raise Hata(f"Ekipte '{ad}' adında biri yok. Ekip: {', '.join(u.name for u in uyeler)}.")
    raise Hata(f"'{ad}' birden fazla kişiye uyuyor: {', '.join(u.name for u in aday)}. Tam adı söyleyin.")


def _zaman(deger: str | None, team: Team) -> datetime:
    """'2026-12-08T22:00' gibi zamanı (ekip saati) UTC'ye çevirir; boşsa şu an."""
    if not deger or _norm(deger) in ("şimdi", "simdi", "now"):
        return datetime.now(UTC)
    try:
        dt = datetime.fromisoformat(deger.strip().replace(" ", "T"))
    except ValueError:
        raise Hata(f"'{deger}' zamanını anlayamadım; YYYY-AA-GGTSS:DD biçiminde verin (ör. 2026-12-08T22:00).") from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(team.timezone))
    return dt.astimezone(UTC)


def _seviye(deger: str) -> ShiftLevel:
    try:
        return _SEVIYE[_norm(deger)]
    except KeyError:
        raise Hata("Seviye 'birincil' ya da 'yedek' olmalı.") from None


def _onem(deger: str) -> IncidentSeverity:
    d = _norm(deger).replace(" ", "")
    harita = {"sev1": "sev1", "1": "sev1", "kritik": "sev1", "sev2": "sev2", "2": "sev2", "yüksek": "sev2",
              "yuksek": "sev2", "sev3": "sev3", "3": "sev3", "düşük": "sev3", "dusuk": "sev3"}
    if d not in harita:
        raise Hata("Önem SEV1 (kritik), SEV2 (yüksek) ya da SEV3 (düşük) olmalı.")
    return IncidentSeverity(harita[d])


def _ariza(session: Session, team: Team, no: int) -> Incident:
    try:
        return inc._load(session, team, no)
    except HTTPException:
        raise Hata(f"{no} numaralı arıza bulunamadı.") from None


# --------------------------------------------------------------------------- okuma araçları


@mcp.tool(annotations=OKUMA)
async def nobetci_kim(ctx: Context, zaman: str | None = None) -> str:
    """Şu an (ya da verilen zamanda) birincil ve yedek nöbetçi, takım lideri ve sıradaki vardiya.
    zaman: isteğe bağlı, ekip saatiyle 'YYYY-AA-GGTSS:DD'. Cevap şu anki tarih ve saati de söyler."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        an = _zaman(zaman, team)
        nobet = oncall.on_call_at(session, team.id, an)
        satirlar = [f"{'Şu an' if not zaman else 'O an'}: {_saat(an, team)} ({team.timezone})."]
        for seviye in (ShiftLevel.PRIMARY, ShiftLevel.SECONDARY):
            s = nobet[seviye]
            ad = _SEVIYE_AD[seviye].capitalize()
            satirlar.append(f"{ad} nöbetçi: {s.user.name}, {_saat(s.ends_at, team)}'e kadar." if s
                            else f"{ad} nöbetçi yok.")
        lider = session.get(User, team.leader_id) if team.leader_id else None
        satirlar.append(f"Takım lideri: {lider.name}." if lider else "Takım lideri atanmamış.")
        sonraki = oncall.next_shifts(session, team.id, an, limit=1)
        if sonraki:
            s = sonraki[0]
            satirlar.append(f"Sıradaki: {s.user.name} ({_SEVIYE_AD[ShiftLevel(s.level)]}), {_saat(s.starts_at, team)}.")
        return " ".join(satirlar)

    return await _calistir(ctx, "nobetci_kim", None, is_)


@mcp.tool(annotations=OKUMA)
async def nobet_takvimi(ctx: Context, gun: int = 3) -> str:
    """Önümüzdeki günlerin nöbet vardiyaları (varsayılan 3 gün, en fazla 14). Vardiya numaralarını da verir."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        g = max(1, min(int(gun), 14))
        simdi = datetime.now(UTC)
        vardiyalar = oncall.shifts_between(session, team.id, simdi, simdi + timedelta(days=g))
        if not vardiyalar:
            return f"Önümüzdeki {g} günde hiç nöbet vardiyası yok."
        return f"Önümüzdeki {g} gün: " + " ".join(
            f"[{s.id}] {_SEVIYE_AD[ShiftLevel(s.level)]}: {s.user.name}, {_saat(s.starts_at, team)} – "
            f"{_saat(s.ends_at, team)}." for s in vardiyalar[:30])

    return await _calistir(ctx, "nobet_takvimi", None, is_)


@mcp.tool(annotations=OKUMA)
async def nobet_bosluklari(ctx: Context, gun: int = 7) -> str:
    """Önümüzdeki günlerde birincil nöbetçisi olmayan aralıklar (varsayılan 7 gün, en fazla 31)."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        g = max(1, min(int(gun), 31))
        simdi = datetime.now(UTC)
        bos = oncall.gaps(session, team.id, simdi, simdi + timedelta(days=g))
        if not bos:
            return f"Önümüzdeki {g} günde nöbet boşluğu yok."
        return f"Birincil nöbetçisi olmayan {len(bos)} aralık var: " + " ".join(
            f"{_saat(b.starts_at, team)} – {_saat(b.ends_at, team)}." for b in bos[:10])

    return await _calistir(ctx, "nobet_bosluklari", None, is_)


@mcp.tool(annotations=OKUMA)
async def ekip_uyeleri(ctx: Context) -> str:
    """Ekip üyeleri ve telefonlarının kayıtlı olup olmadığı (numaralar söylenmez)."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        uyeler = _uyeler(session, team)
        return f"{team.name} ekibinde {len(uyeler)} kişi var: " + ", ".join(
            f"{u.name}{'' if u.phone else ' (telefonu kayıtlı değil)'}" for u in uyeler) + "."

    return await _calistir(ctx, "ekip_uyeleri", None, is_)


@mcp.tool(annotations=OKUMA)
async def son_alarmlar(ctx: Context, adet: int = 5) -> str:
    """Son alarmlar: ad, zaman, durum (kim üstlendi), bağlı olduğu arıza. Alarm numaralarını da verir."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        n = max(1, min(int(adet), 15))
        alarmlar = session.scalars(select(Alarm).where(Alarm.team_id == team.id)
                                   .order_by(Alarm.started_at.desc()).limit(n)).all()
        if not alarmlar:
            return "Alarm kaydı yok."
        return " ".join(
            f"[{a.id}] {a.name}, {_saat(a.started_at, team)}, {_ALARM_AD[a.status]}"
            + (f" ({a.acknowledged_by})" if a.acknowledged_by else "")
            + (f", {a.incident_id} numaralı arızaya bağlı" if a.incident_id else "") + "."
            for a in alarmlar)

    return await _calistir(ctx, "son_alarmlar", None, is_)


@mcp.tool(annotations=OKUMA)
async def arizalar(ctx: Context, durum: str = "aktif") -> str:
    """Arızalar. durum: 'aktif' (açık ve incelenen, varsayılan), 'hepsi', 'açık', 'inceleniyor', 'çözüldü', 'kapandı'."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        q = select(Incident).options(selectinload(Incident.participants)).where(Incident.team_id == team.id)
        d = _norm(durum)
        if d == "aktif":
            q = q.where(Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING]))
        elif d != "hepsi":
            if d not in _DURUM:
                raise Hata("Durum 'aktif', 'hepsi', 'açık', 'inceleniyor', 'çözüldü' ya da 'kapandı' olmalı.")
            q = q.where(Incident.status == _DURUM[d])
        liste = session.scalars(q.order_by(Incident.started_at.desc()).limit(10)).all()
        if not liste:
            return "Süren arıza yok." if d == "aktif" else "Bu durumda arıza yok."
        return " ".join(
            f"[{i.id}] {i.title}: {inc.SEVERITY_LABEL[i.severity]}, {_DURUM_AD[i.status]}, "
            f"{_saat(i.started_at, team)} başladı"
            + (f", {sum(1 for p in i.participants if p.status == ParticipantStatus.JOINED)} kişi kriz hattında"
               if any(p.status == ParticipantStatus.JOINED for p in i.participants) else "") + "."
            for i in liste)

    return await _calistir(ctx, "arizalar", None, is_)


@mcp.tool(annotations=OKUMA)
async def ariza_detayi(ctx: Context, ariza_no: int) -> str:
    """Bir arızanın ayrıntısı: önem, durum, yönetici, katılımcıların kriz hattı durumu, son olaylar, rapor."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        i = _ariza(session, team, ariza_no)
        p = [f"[{i.id}] {i.title}. {inc.SEVERITY_LABEL[i.severity]}, {_DURUM_AD[i.status]}, "
             f"{_saat(i.started_at, team)} başladı."]
        if i.summary:
            p.append(f"Özet: {i.summary[:400]}")
        p.append(f"Arıza yöneticisi: {i.commander.name}." if i.commander else "Arıza yöneticisi atanmamış.")
        if i.participants:
            p.append("Katılımcılar: " + ", ".join(
                f"{k.user.name} {_KATILIM_AD[k.status]}" + (f" ({k.note})" if k.note else "") for k in i.participants) + ".")
        if i.alarms:
            p.append("Bağlı alarmlar: " + ", ".join(a.name for a in i.alarms) + ".")
        son = list(reversed(i.events))[:5]
        if son:
            p.append("Son olaylar: " + " ".join(f"{_saat(e.at, team, tarihli=False)} {e.text}." for e in son))
        if i.root_cause:
            p.append(f"Kök neden: {i.root_cause[:300]}")
        return " ".join(p)

    return await _calistir(ctx, "ariza_detayi", None, is_)


# --------------------------------------------------------------------------- nöbet yönetimi


@mcp.tool(annotations=YAZMA)
async def nobet_devret(ctx: Context, yeni_kisi: str, seviye: str = "birincil", zaman: str | None = None,
                       onaylandi: bool = False) -> str:
    """Bir nöbeti başka birine devreder. Varsayılan: şu anki birincil nöbet, şu andan itibaren yeni kişiye geçer
    (vardiya bölünür). zaman verilirse o anı kapsayan vardiya devredilir; henüz başlamamışsa tamamı devredilir.
    seviye: 'birincil' ya da 'yedek'. Önce onaylandi=false ile çağırıp kullanıcıdan onay al."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        sev = _seviye(seviye)
        an = _zaman(zaman, team)
        yeni = _kisi(session, team, yeni_kisi)
        s = oncall.on_call_at(session, team.id, an)[sev]
        if s is None:
            raise Hata(f"O an {_SEVIYE_AD[sev]} nöbet vardiyası yok. Yeni vardiya için nobet_ekle kullanılabilir.")
        if s.user_id == yeni.id:
            raise Hata(f"Bu nöbet zaten {yeni.name} kişisinde.")
        simdi = datetime.now(UTC).replace(second=0, microsecond=0)
        bolunecek = s.starts_at < simdi and s.ends_at - simdi >= MIN_SHIFT and simdi - s.starts_at >= MIN_SHIFT
        if bolunecek:
            ozet = (f"{s.user.name} kişisinin {_SEVIYE_AD[sev]} nöbeti şu andan ({_saat(simdi, team, False)}) "
                    f"{_saat(s.ends_at, team)}'e kadar {yeni.name} kişisine geçecek.")
        else:
            ozet = (f"{_saat(s.starts_at, team)} – {_saat(s.ends_at, team)} {_SEVIYE_AD[sev]} nöbeti "
                    f"{s.user.name} yerine {yeni.name} kişisine verilecek.")
        if not yeni.phone:
            ozet += f" Dikkat: {yeni.name} kişisinin telefonu kayıtlı değil, alarmda aranamaz."
        if not onaylandi:
            return _onay_iste(ozet)
        eski = s.user.name
        not_ = f"{eski} yerine ({_aktor(anahtar)})"[:200]
        if bolunecek:
            bitis = s.ends_at
            s.ends_at = simdi
            session.flush()
            _validate(session, team, yeni.id, simdi, bitis, sev)
            session.add(Shift(team_id=team.id, user_id=yeni.id, level=sev, starts_at=simdi, ends_at=bitis, note=not_))
        else:
            s.user_id = yeni.id
            s.note = not_
        session.commit()
        log.info("mcp_shift_handover", extra={"team_id": team.id, "shift_id": s.id, "token_id": anahtar.id})
        return f"Tamam. {ozet.replace('geçecek', 'geçti').replace('verilecek', 'verildi')}"

    return await _calistir(ctx, "nobet_devret", "can_manage_shifts", is_)


@mcp.tool(annotations=YAZMA)
async def nobet_ekle(ctx: Context, kisi: str, baslangic: str, bitis: str, seviye: str = "birincil",
                     onaylandi: bool = False) -> str:
    """Yeni nöbet vardiyası ekler. baslangic/bitis: ekip saatiyle 'YYYY-AA-GGTSS:DD'. seviye: 'birincil' ya da
    'yedek'. Aynı seviyede çakışan vardiya olamaz. Önce onaylandi=false ile çağırıp kullanıcıdan onay al."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        sev = _seviye(seviye)
        u = _kisi(session, team, kisi)
        b, e = _zaman(baslangic, team), _zaman(bitis, team)
        cakisan = oncall.find_overlap(session, team.id, sev, b, e)
        if cakisan:
            raise Hata(f"Bu saatlerde zaten {_SEVIYE_AD[sev]} nöbetçi var: {cakisan.user.name}, "
                       f"{_saat(cakisan.starts_at, team)} – {_saat(cakisan.ends_at, team)}. Devretmek için nobet_devret.")
        _validate(session, team, u.id, b, e, sev)  # süre ve üyelik kuralları
        ozet = f"{u.name} için {_saat(b, team)} – {_saat(e, team)} {_SEVIYE_AD[sev]} nöbeti eklenecek."
        if not onaylandi:
            session.rollback()
            return _onay_iste(ozet)
        session.add(Shift(team_id=team.id, user_id=u.id, level=sev, starts_at=b, ends_at=e,
                          note=f"{_aktor(anahtar)}"[:200]))
        session.commit()
        return "Tamam. " + ozet.replace("eklenecek", "eklendi")

    return await _calistir(ctx, "nobet_ekle", "can_manage_shifts", is_)


# --------------------------------------------------------------------------- arıza yönetimi


@mcp.tool(annotations=YAZMA)
async def ariza_ac(ctx: Context, baslik: str, onem: str = "SEV2", ozet: str | None = None,
                   alarm_no: int | None = None, yonetici: str | None = None, onaylandi: bool = False) -> str:
    """Arıza kaydı açar. onem: SEV1 (kritik), SEV2 (yüksek), SEV3 (düşük). alarm_no verilirse alarm arızaya bağlanır.
    yonetici: arızayı yönetecek kişinin adı (isteğe bağlı). Önce onaylandi=false ile çağırıp onay al."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        sev = _onem(onem)
        y = _kisi(session, team, yonetici) if yonetici else None
        metin = (f"'{baslik}' başlıklı {inc.SEVERITY_LABEL[sev]} arıza açılacak"
                 + (f", {alarm_no} numaralı alarm bağlanacak" if alarm_no else "")
                 + (f", yöneticisi {y.name} olacak" if y else "") + ".")
        if not onaylandi:
            return _onay_iste(metin)
        i = inc.open_incident(session, team, title=baslik, severity=sev, summary=ozet, alarm_id=alarm_no,
                              commander=y, created_by=None, actor=_aktor(anahtar))
        return f"Tamam, {i.id} numaralı arıza açıldı: {i.title}."

    return await _calistir(ctx, "ariza_ac", "can_manage_incidents", is_)


@mcp.tool(annotations=YAZMA)
async def ariza_durumu_degistir(ctx: Context, ariza_no: int, durum: str, onaylandi: bool = False) -> str:
    """Arıza durumunu değiştirir: 'açık', 'inceleniyor', 'çözüldü', 'kapandı'. Önce onaylandi=false ile çağır."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        yeni = _DURUM.get(_norm(durum))
        if yeni is None:
            raise Hata("Durum 'açık', 'inceleniyor', 'çözüldü' ya da 'kapandı' olmalı.")
        i = _ariza(session, team, ariza_no)
        if i.status == yeni:
            return f"{i.id} numaralı arıza zaten {_DURUM_AD[yeni]}."
        metin = f"{i.id} numaralı '{i.title}' arızası {_DURUM_AD[i.status]} durumundan {_DURUM_AD[yeni]} yapılacak."
        if not onaylandi:
            return _onay_iste(metin)
        inc._set_status(i, yeni, _aktor(anahtar))
        session.commit()
        return f"Tamam, {i.id} numaralı arıza artık {_DURUM_AD[yeni]}."

    return await _calistir(ctx, "ariza_durumu_degistir", "can_manage_incidents", is_)


@mcp.tool(annotations=YAZMA)
async def arizaya_not_ekle(ctx: Context, ariza_no: int, not_metni: str) -> str:
    """Arızanın zaman çizelgesine not ekler (bulgu, karar, yapılan işlem). Onay gerekmez."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        metin = (not_metni or "").strip()[:2000]
        if not metin:
            raise Hata("Not boş olamaz.")
        i = _ariza(session, team, ariza_no)
        inc._event(i, "note", metin, _aktor(anahtar))
        session.commit()
        return f"Not {i.id} numaralı arızaya eklendi."

    return await _calistir(ctx, "arizaya_not_ekle", "can_manage_incidents", is_)


@mcp.tool(annotations=YAZMA)
async def arizaya_kisi_ekle(ctx: Context, ariza_no: int, kisi: str, rol: str | None = None) -> str:
    """Arızaya katılımcı ekler (henüz aramaz; aramak için kriz_hattina_cagir). rol: ör. 'veritabanı uzmanı'."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        i = _ariza(session, team, ariza_no)
        u = _kisi(session, team, kisi)
        if any(p.user_id == u.id for p in i.participants):
            return f"{u.name} zaten {i.id} numaralı arızanın katılımcısı."
        if len(i.participants) >= inc.MAX_PARTICIPANTS:
            raise Hata("Bu arızada katılımcı sınırına ulaşıldı.")
        i.participants.append(IncidentParticipant(user_id=u.id, role=(rol or "").strip()[:60] or None))
        inc._event(i, "participant", f"Katılımcı eklendi: {u.name}" + (f" ({rol})" if rol else ""), _aktor(anahtar))
        session.commit()
        return f"{u.name} {i.id} numaralı arızaya eklendi" + ("" if u.phone else " (telefonu kayıtlı değil)") + "."

    return await _calistir(ctx, "arizaya_kisi_ekle", "can_manage_incidents", is_)


@mcp.tool(annotations=ARAMA)
async def kriz_hattina_cagir(ctx: Context, ariza_no: int, kisiler: list[str] | None = None,
                             onaylandi: bool = False) -> str:
    """Arıza katılımcılarını SERA ile telefonla kriz hattına çağırır. kisiler: adlar (listede yoksa önce eklenir);
    boşsa henüz hatta olmayan tüm katılımcılar. Önce onaylandi=false ile çağırıp kullanıcıdan onay al."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        i = _ariza(session, team, ariza_no)
        if i.status == IncidentStatus.CLOSED:
            raise Hata("Kapalı arıza için kriz hattı açılamaz.")
        if kisiler:
            secilen = [_kisi(session, team, k) for k in kisiler]
            mevcut = {p.user_id: p for p in i.participants}
            hedef_kisiler = secilen
        else:
            mevcut = {p.user_id: p for p in i.participants}
            hedef_kisiler = [p.user for p in i.participants
                             if p.status not in (ParticipantStatus.JOINED, ParticipantStatus.CALLING)]
        hedef_kisiler = [u for u in hedef_kisiler
                         if not (u.id in mevcut and mevcut[u.id].status in (ParticipantStatus.JOINED,
                                                                              ParticipantStatus.CALLING))]
        if not hedef_kisiler:
            return "Çağrılacak kimse yok: herkes zaten hatta ya da aranıyor."
        adlar = ", ".join(u.name for u in hedef_kisiler)
        metin = f"SERA {adlar} kişilerini {i.id} numaralı '{i.title}' arızası için telefonla kriz hattına çağıracak."
        telefonsuz = [u.name for u in hedef_kisiler if not u.phone]
        if telefonsuz:
            metin += f" Telefonu kayıtlı olmayanlar aranamaz: {', '.join(telefonsuz)}."
        if not onaylandi:
            return _onay_iste(metin)
        aktor = _aktor(anahtar)
        for u in hedef_kisiler:
            if u.id not in mevcut:
                p = IncidentParticipant(user_id=u.id)
                p.user = u
                i.participants.append(p)
                mevcut[u.id] = p
                inc._event(i, "participant", f"Katılımcı eklendi: {u.name}", aktor)
        session.flush()
        inc.call_to_bridge(session, i, [mevcut[u.id] for u in hedef_kisiler], direct=False, actor=aktor)
        sonuc = {u.name: mevcut[u.id].status for u in hedef_kisiler}
        aranan = [ad for ad, d in sonuc.items() if d == ParticipantStatus.CALLING]
        olmayan = [ad for ad, d in sonuc.items() if d != ParticipantStatus.CALLING]
        return ("SERA arıyor: " + ", ".join(aranan) + "." if aranan else "Kimse aranamadı.") + (
            f" Aranamayanlar: {', '.join(olmayan)}." if olmayan else "") + " Durumu ariza_detayi ile sorabilirsin."

    return await _calistir(ctx, "kriz_hattina_cagir", "can_manage_incidents", is_)


@mcp.tool(annotations=ARAMA)
async def kisiyi_ara(ctx: Context, kisi: str, konu: str, mesaj: str, onaylandi: bool = False) -> str:
    """SERA bir ekip üyesini telefonla arar ve verilen mesajı iletir (ör. 'Ödeme servisine bakabilir misin?').
    konu: kısa başlık; mesaj: SERA'nın söyleyeceği ayrıntı. Önce onaylandi=false ile çağırıp onay al."""

    def is_(session: Session, anahtar: ApiToken, team: Team) -> str:
        u = _kisi(session, team, kisi)
        if not u.phone:
            raise Hata(f"{u.name} kişisinin telefonu kayıtlı değil.")
        metin = f"SERA {u.name} kişisini arayıp '{konu}' konusunu iletecek: {mesaj[:200]}"
        if not onaylandi:
            return _onay_iste(metin)
        sonuc = inc._sera("POST", "/api/v1/aramalar", {
            "telefon": u.phone,
            "kisi_adi": u.name.split(" ")[0],
            "alarm": {"ad": konu.strip()[:200] or "Bilgilendirme", "onem": "bilgi", "detay": mesaj.strip()[:1000]},
        })
        log.info("mcp_person_call", extra={"team_id": team.id, "token_id": anahtar.id})
        return f"Tamam, SERA {u.name} kişisini arıyor (görüşme {str(sonuc.get('gorusme_id', ''))[:8]})."

    return await _calistir(ctx, "kisiyi_ara", "can_manage_incidents", is_)


# --------------------------------------------------------------------------- HTTP uygulaması


class AnahtarKapisi:
    """/mcp isteklerinde geçerli bir Purpleline anahtarı arar (hızlı ret). Araçlar anahtarı yine kendileri
    doğrular ve izinleri denetler."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/mcp") and scope["method"] != "OPTIONS":
            basliklar = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
            ham = _ham_anahtar(basliklar)

            def gecerli() -> bool:
                with SessionLocal() as session:
                    return _anahtar_bul(session, ham) is not None

            if not ham or not await anyio.to_thread.run_sync(gecerli):
                log.warning("mcp_auth_failed")
                await JSONResponse({"error": "unauthorized"}, status_code=401)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def mcp_uygulamasi():
    """Purpleline API'ye bağlanacak MCP uygulaması (yol: /mcp). Yaşam döngüsü main.py'de başlatılır."""
    app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        host="0.0.0.0",
        # Asıl koruma zorunlu anahtar; Origin/Host denetimi vekil (Traefik) arkasında gereksiz ret üretir
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return app, AnahtarKapisi(app)
