"use server";

// Formlardan gelen istekleri backend'e ileten Server Action'lar.
// Tarayıcı backend'le doğrudan konuşmaz. Yetki kontrolünün asıl yeri backend'dir; burada sadece
// kullanıcıya hızlı geri bildirim için basit kontroller var.

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import * as api from "@/lib/api";
import { ApiError, type Level, type Role } from "@/lib/api";
import { clearSessionCookie, getSessionToken, requireToken, safeNext, setSessionCookie } from "@/lib/session";

export type FormState = { error?: string; ok?: string; token?: string; values?: Record<string, string> };

const str = (fd: FormData, key: string) => String(fd.get(key) ?? "").trim();
const message = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);
const teamPath = (slug: string) => `/ekipler/${encodeURIComponent(slug)}`;

// --------------------------------------------------------------------------- üyelik

export async function registerAction(_prev: FormState, fd: FormData): Promise<FormState> {
  const values = { name: str(fd, "name"), email: str(fd, "email"), phone: str(fd, "phone") };
  const password = String(fd.get("password") ?? "");
  if (values.name.length < 2) return { values, error: "Lütfen adınızı ve soyadınızı yazın." };
  if (!values.email.includes("@")) return { values, error: "Lütfen geçerli bir e-posta adresi yazın." };
  if (password.length < 8) return { values, error: "Şifre en az 8 karakter olmalı." };
  if (password !== String(fd.get("password2") ?? "")) return { values, error: "Şifreler birbirini tutmuyor." };
  try {
    const res = await api.register({ ...values, phone: values.phone || null, password });
    await setSessionCookie(res.token, res.expires_at);
  } catch (e) {
    return { values, error: message(e, "Kullanıcı oluşturulamadı.") };
  }
  redirect(safeNext(str(fd, "sonra")));
}

export async function loginAction(_prev: FormState, fd: FormData): Promise<FormState> {
  const values = { email: str(fd, "email") };
  const password = String(fd.get("password") ?? "");
  if (!values.email || !password) return { values, error: "E-posta ve şifrenizi yazın." };
  try {
    const res = await api.login({ email: values.email, password });
    await setSessionCookie(res.token, res.expires_at);
  } catch (e) {
    return { values, error: message(e, "Giriş yapılamadı.") };
  }
  redirect(safeNext(str(fd, "sonra")));
}

export async function logoutAction(): Promise<void> {
  const token = await getSessionToken();
  if (token) {
    try {
      await api.logout(token);
    } catch {}
  }
  await clearSessionCookie();
  redirect("/giris");
}

export async function updateProfileAction(_prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const name = str(fd, "name");
  const phone = str(fd, "phone");
  try {
    await api.updateMe(token, phone ? { name, phone } : { name, clear_phone: true });
  } catch (e) {
    return { error: message(e, "Bilgiler kaydedilemedi.") };
  }
  refresh();
  return { ok: "Bilgileriniz kaydedildi." };
}

export async function changePasswordAction(_prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const current_password = String(fd.get("current_password") ?? "");
  const new_password = String(fd.get("new_password") ?? "");
  if (new_password.length < 8) return { error: "Yeni şifre en az 8 karakter olmalı." };
  if (new_password !== String(fd.get("new_password2") ?? "")) return { error: "Yeni şifreler birbirini tutmuyor." };
  try {
    await api.changePassword(token, { current_password, new_password });
  } catch (e) {
    return { error: message(e, "Şifre değiştirilemedi.") };
  }
  return { ok: "Şifreniz değiştirildi. Diğer cihazlardaki oturumlar kapatıldı." };
}

// --------------------------------------------------------------------------- ekipler

export async function createTeamAction(_prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const values = { name: str(fd, "name"), slug: str(fd, "slug") };
  if (values.name.length < 2) return { values, error: "Ekip adı en az 2 karakter olmalı." };
  let slug: string;
  try {
    slug = (await api.createTeam(token, { name: values.name, slug: values.slug || null })).slug;
  } catch (e) {
    return { values, error: message(e, "Ekip oluşturulamadı.") };
  }
  redirect(teamPath(slug));
}

export async function updateTeamAction(slug: string, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const leader = str(fd, "leader");
  try {
    await api.updateTeam(token, slug, {
      name: str(fd, "name"),
      timezone: str(fd, "timezone") || undefined,
      ...(leader ? { leader_user_id: Number(leader) } : { clear_leader: true }),
    });
  } catch (e) {
    return { error: message(e, "Ekip bilgileri kaydedilemedi.") };
  }
  refresh();
  return { ok: "Ekip bilgileri kaydedildi." };
}

export async function deleteTeamAction(slug: string, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  if (str(fd, "confirm") !== slug) return { error: `Silmek için kutuya ekibin kısa adını (${slug}) yazın.` };
  try {
    await api.deleteTeam(token, slug);
  } catch (e) {
    return { error: message(e, "Ekip silinemedi.") };
  }
  redirect("/ekipler");
}

// --------------------------------------------------------------------------- üyeler

export async function addMemberAction(slug: string, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const email = str(fd, "email");
  const role = (str(fd, "role") || "member") as Role;
  if (!email.includes("@")) return { values: { email }, error: "Lütfen geçerli bir e-posta adresi yazın." };
  try {
    const m = await api.addMember(token, slug, { email, role });
    refresh();
    return { ok: `${m.name} ekibe eklendi.` };
  } catch (e) {
    return { values: { email }, error: message(e, "Üye eklenemedi.") };
  }
}

export async function changeRoleAction(slug: string, userId: number, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.changeRole(token, slug, userId, str(fd, "role") as Role);
  } catch (e) {
    return { error: message(e, "Rol değiştirilemedi.") };
  }
  refresh();
  return {};
}

export async function removeMemberAction(slug: string, userId: number, self: boolean): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.removeMember(token, slug, userId);
  } catch (e) {
    return { error: message(e, "Üye çıkarılamadı.") };
  }
  if (self) redirect("/ekipler");
  refresh();
  return {};
}

// --------------------------------------------------------------------------- vardiyalar

function readShift(fd: FormData): { data: api.ShiftInput; values: Record<string, string> } | { error: string; values: Record<string, string> } {
  const values = {
    user_id: str(fd, "user_id"),
    starts_at: str(fd, "starts_at"),
    ends_at: str(fd, "ends_at"),
    level: str(fd, "level") || "1",
    note: str(fd, "note"),
  };
  const user_id = Number(values.user_id);
  if (!Number.isInteger(user_id) || user_id <= 0) return { values, error: "Nöbetçiyi seçin." };
  if (!values.starts_at || !values.ends_at) return { values, error: "Başlangıç ve bitiş zamanını girin." };
  if (values.ends_at <= values.starts_at) return { values, error: "Bitiş, başlangıçtan sonra olmalı." };
  // Saat dilimi eklenmez: backend bu zamanları ekibin saat dilimine göre yorumlar.
  return {
    values,
    data: {
      user_id,
      starts_at: values.starts_at,
      ends_at: values.ends_at,
      level: (values.level === "2" ? 2 : 1) as Level,
      note: values.note || null,
    },
  };
}

export async function createShiftAction(slug: string, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const parsed = readShift(fd);
  if ("error" in parsed) return parsed;
  try {
    await api.createShift(token, slug, parsed.data);
  } catch (e) {
    return { values: parsed.values, error: message(e, "Vardiya eklenemedi.") };
  }
  refresh();
  // Aynı kişiye ardışık vardiya girmeyi kolaylaştır: kişi ve seviye kalsın, saatler sıradaki vardiyaya kaysın
  return {
    ok: "Vardiya eklendi.",
    values: { user_id: parsed.values.user_id, level: parsed.values.level, starts_at: parsed.values.ends_at },
  };
}

export async function updateShiftAction(slug: string, id: number, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const parsed = readShift(fd);
  if ("error" in parsed) return parsed;
  try {
    await api.updateShift(token, slug, id, parsed.data);
  } catch (e) {
    return { values: parsed.values, error: message(e, "Vardiya kaydedilemedi.") };
  }
  redirect(teamPath(slug));
}

export async function deleteShiftAction(slug: string, id: number): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.deleteShift(token, slug, id);
  } catch (e) {
    return { error: message(e, "Vardiya silinemedi.") };
  }
  redirect(teamPath(slug));
}

// --------------------------------------------------------------------------- entegrasyon anahtarları

export async function createTokenAction(slug: string, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const name = str(fd, "name");
  if (name.length < 2) return { error: "Anahtara bir ad verin (ör. n8n alarm akışı)." };
  try {
    const created = await api.createToken(token, slug, name, {
      can_write_alarms: fd.get("can_write_alarms") === "on",
      can_manage_shifts: fd.get("can_manage_shifts") === "on",
      can_manage_incidents: fd.get("can_manage_incidents") === "on",
    });
    refresh();
    return { token: created.token, ok: `"${created.name}" anahtarı oluşturuldu.` };
  } catch (e) {
    return { error: message(e, "Anahtar oluşturulamadı.") };
  }
}

export async function setTokenPermissionAction(
  slug: string,
  id: number,
  perm: api.TokenPermission,
  value: boolean,
): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.updateToken(token, slug, id, perm, value);
  } catch (e) {
    return { error: message(e, "Anahtar izni değiştirilemedi.") };
  }
  refresh();
  return {};
}

export async function revokeTokenAction(slug: string, id: number): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.revokeToken(token, slug, id);
  } catch (e) {
    return { error: message(e, "Anahtar iptal edilemedi.") };
  }
  refresh();
  return {};
}

// --------------------------------------------------------------------------- arıza süreçleri

const incidentPath = (slug: string, id: number) => `${teamPath(slug)}/arizalar/${id}`;
const SEVERITIES = ["sev1", "sev2", "sev3"] as const;
const asSeverity = (v: string) => (SEVERITIES.includes(v as (typeof SEVERITIES)[number]) ? (v as api.IncidentSeverity) : "sev2");

export async function createIncidentAction(slug: string, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const values = { title: str(fd, "title"), summary: str(fd, "summary"), severity: str(fd, "severity"), commander: str(fd, "commander") };
  if (values.title.length < 2) return { values, error: "Arıza için kısa bir başlık yazın." };
  let id: number;
  try {
    id = (
      await api.createIncident(token, slug, {
        title: values.title,
        severity: asSeverity(values.severity),
        summary: values.summary || undefined,
        commander_id: values.commander ? Number(values.commander) : undefined,
      })
    ).id;
  } catch (e) {
    return { values, error: message(e, "Arıza açılamadı.") };
  }
  redirect(incidentPath(slug, id));
}

/** Alarm ayrıntısındaki "Arıza aç": alarmın bilgileriyle arıza açar ve arızaya gider. */
export async function openIncidentFromAlarmAction(slug: string, alarmId: number, severity: string): Promise<FormState> {
  const token = await requireToken();
  let id: number;
  try {
    id = (await api.createIncident(token, slug, { alarm_id: alarmId, severity: asSeverity(severity) })).id;
  } catch (e) {
    return { error: message(e, "Arıza açılamadı.") };
  }
  redirect(incidentPath(slug, id));
}

export async function updateIncidentAction(slug: string, id: number, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const data: api.IncidentPatch = {};
  for (const key of ["title", "summary", "root_cause", "resolution", "follow_ups"] as const) {
    if (fd.has(key)) data[key] = str(fd, key);
  }
  if (fd.has("severity")) data.severity = asSeverity(str(fd, "severity"));
  if (fd.has("status")) data.status = str(fd, "status") as api.IncidentStatus;
  if (fd.has("commander") && str(fd, "commander")) data.commander_id = Number(str(fd, "commander"));
  try {
    await api.updateIncident(token, slug, id, data);
  } catch (e) {
    return { error: message(e, "Arıza güncellenemedi.") };
  }
  refresh();
  return { ok: "Kaydedildi." };
}

export async function setIncidentStatusAction(slug: string, id: number, status: api.IncidentStatus): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.updateIncident(token, slug, id, { status });
  } catch (e) {
    return { error: message(e, "Durum değiştirilemedi.") };
  }
  refresh();
  return {};
}

export async function deleteIncidentAction(slug: string, id: number): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.deleteIncident(token, slug, id);
  } catch (e) {
    return { error: message(e, "Arıza silinemedi.") };
  }
  redirect(`${teamPath(slug)}/arizalar`);
}

export async function addIncidentNoteAction(slug: string, id: number, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const text = str(fd, "text");
  if (!text) return { error: "Not boş olamaz." };
  try {
    await api.addIncidentNote(token, slug, id, text);
  } catch (e) {
    return { values: { text }, error: message(e, "Not eklenemedi.") };
  }
  refresh();
  return { ok: "Not eklendi." };
}

export async function addParticipantAction(slug: string, id: number, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const userId = Number(str(fd, "user_id"));
  if (!userId) return { error: "Bir kişi seçin." };
  try {
    await api.addIncidentParticipant(token, slug, id, { user_id: userId, role: str(fd, "role") || undefined });
  } catch (e) {
    return { error: message(e, "Katılımcı eklenemedi.") };
  }
  refresh();
  return { ok: "Eklendi." };
}

export async function removeParticipantAction(slug: string, id: number, pid: number): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.removeIncidentParticipant(token, slug, id, pid);
  } catch (e) {
    return { error: message(e, "Katılımcı çıkarılamadı.") };
  }
  refresh();
  return {};
}

export async function callParticipantsAction(
  slug: string,
  id: number,
  participantIds: number[] | null,
  direct: boolean,
): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.callIncidentParticipants(token, slug, id, { ...(participantIds ? { participant_ids: participantIds } : {}), direct });
  } catch (e) {
    return { error: message(e, "Çağrı başlatılamadı.") };
  }
  refresh();
  return {};
}

export async function bridgeControlAction(
  slug: string,
  id: number,
  pid: number,
  action: "mute" | "unmute" | "remove",
): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.bridgeControl(token, slug, id, pid, action);
  } catch (e) {
    return { error: message(e, "İşlem yapılamadı.") };
  }
  refresh();
  return {};
}

export async function unlinkAlarmAction(slug: string, id: number, alarmId: number): Promise<FormState> {
  const token = await requireToken();
  try {
    await api.unlinkIncidentAlarm(token, slug, id, alarmId);
  } catch (e) {
    return { error: message(e, "Alarm ayrılamadı.") };
  }
  refresh();
  return {};
}

export async function linkAlarmToIncidentAction(slug: string, alarmId: number, _prev: FormState, fd: FormData): Promise<FormState> {
  const token = await requireToken();
  const id = Number(str(fd, "incident"));
  if (!id) return { error: "Bir arıza seçin." };
  try {
    await api.linkIncidentAlarm(token, slug, id, alarmId);
  } catch (e) {
    return { error: message(e, "Alarm arızaya bağlanamadı.") };
  }
  redirect(incidentPath(slug, id));
}
