// Tarih/saat ve etiket yardımcıları. Tüm saatler EKİBİN saat dilimine göre gösterilir.

import type { AlarmStatus, CallOutcome, Level, Role } from "./api";

export const BRAND = "Purpleline";

export const ROLE_LABEL: Record<Role, string> = { owner: "Kurucu", admin: "Yönetici", member: "Üye" };
export const LEVEL_LABEL: Record<Level, string> = { 1: "Birincil", 2: "Yedek" };

export const ALARM_STATUS: Record<AlarmStatus, { label: string; cls: string }> = {
  calling: { label: "Aranıyor", cls: "bg-warn-soft text-warn" },
  acknowledged: { label: "Üstlenildi", cls: "bg-secondary-soft text-secondary" },
  unreached: { label: "Ulaşılamadı", cls: "bg-danger-soft text-danger" },
};

export const OUTCOME_LABEL: Record<CallOutcome, string> = {
  acknowledged: "Üstlendi",
  escalated: "Sıradakine geçildi",
  unreached: "Ulaşılamadı",
};

export const CALL_RESULT_LABEL: Record<string, string> = {
  // SERA (arama_sonucu)
  cevaplandi: "açtı",
  cevapsiz: "açmadı",
  mesgul: "meşgul",
  telesekreter: "telesekreter",
  basarisiz: "bağlanamadı",
  iptal: "iptal edildi",
  kesildi: "yarım kaldı",
  // ElevenLabs (eski kayıtlar)
  answered: "açtı",
  voicemail: "telesekreter",
  busy: "meşgul",
  no_answer: "açmadı",
  failed: "bağlanamadı",
};

export const INCIDENT_STATUS: Record<string, { label: string; cls: string }> = {
  open: { label: "Açık", cls: "bg-danger-soft text-danger" },
  investigating: { label: "İnceleniyor", cls: "bg-warn-soft text-warn" },
  resolved: { label: "Çözüldü", cls: "bg-secondary-soft text-secondary" },
  closed: { label: "Kapandı", cls: "bg-card text-muted" },
};

export const INCIDENT_SEVERITY: Record<string, { label: string; hint: string; cls: string }> = {
  sev1: { label: "SEV1", hint: "Kritik: hizmet durdu ya da çok sayıda kullanıcı etkileniyor", cls: "bg-danger text-background" },
  sev2: { label: "SEV2", hint: "Yüksek: önemli bir özellik bozuk ya da ciddi yavaşlık", cls: "bg-warn-soft text-warn" },
  sev3: { label: "SEV3", hint: "Düşük: sınırlı etki", cls: "bg-card text-muted" },
};

export const PARTICIPANT_STATUS: Record<string, { label: string; cls: string }> = {
  added: { label: "Çağrılmadı", cls: "bg-card text-muted" },
  calling: { label: "SERA arıyor…", cls: "bg-brand-soft text-brand" },
  joined: { label: "Hatta", cls: "bg-secondary-soft text-secondary" },
  left: { label: "Hattan ayrıldı", cls: "bg-card text-muted" },
  declined: { label: "Katılamıyor", cls: "bg-warn-soft text-warn" },
  unreached: { label: "Ulaşılamadı", cls: "bg-danger-soft text-danger" },
};

export const SEVERITY: Record<string, { label: string; cls: string }> = {
  kritik: { label: "Kritik", cls: "bg-danger text-background" },
  uyari: { label: "Uyarı", cls: "bg-warn-soft text-warn" },
  bilgi: { label: "Bilgi", cls: "bg-card text-muted" },
};

export function seconds(s: number | null): string {
  if (s == null) return "";
  if (s < 60) return `${s} sn`;
  return `${Math.floor(s / 60)} dk ${s % 60} sn`;
}

const fmt = (tz: string, opts: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("tr-TR", { timeZone: tz, ...opts });

export const fmtTime = (iso: string, tz: string) => fmt(tz, { hour: "2-digit", minute: "2-digit" }).format(new Date(iso));

export const fmtDateTime = (iso: string, tz: string) =>
  fmt(tz, { day: "numeric", month: "short", weekday: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));

export const fmtDay = (d: Date, tz: string) => fmt(tz, { weekday: "long", day: "numeric", month: "long" }).format(d);

export const fmtDate = (iso: string, tz: string) => fmt(tz, { day: "numeric", month: "long", year: "numeric" }).format(new Date(iso));

/** 'Europe/Istanbul' saatinde bir anın bileşenleri. */
function parts(ts: number, tz: string) {
  const p = Object.fromEntries(
    fmt(tz, { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" })
      .formatToParts(new Date(ts))
      .filter((x) => x.type !== "literal")
      .map((x) => [x.type, Number(x.value)]),
  );
  return p as { year: number; month: number; day: number; hour: number; minute: number; second: number };
}

/** Saat dilimindeki yerel tarih/saati gerçek bir ana (UTC) çevirir. */
export function zonedToDate(y: number, m: number, d: number, h: number, min: number, tz: string): Date {
  const guess = Date.UTC(y, m - 1, d, h, min);
  const offset = (ts: number) => {
    const p = parts(ts, tz);
    return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - ts;
  };
  let ts = guess - offset(guess);
  ts = guess - offset(ts); // yaz saati geçişleri için ikinci düzeltme
  return new Date(ts);
}

/** Bir anın ekip saatindeki tarihi: 'YYYY-MM-DD'. */
export function localDateKey(d: Date, tz: string): string {
  const p = parts(d.getTime(), tz);
  return `${p.year}-${String(p.month).padStart(2, "0")}-${String(p.day).padStart(2, "0")}`;
}

/** <input type="datetime-local"> için: 'YYYY-MM-DDTHH:mm' (ekip saatinde). */
export function toLocalInput(iso: string | Date, tz: string): string {
  const p = parts(new Date(iso).getTime(), tz);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${p.year}-${pad(p.month)}-${pad(p.day)}T${pad(p.hour)}:${pad(p.minute)}`;
}

/** 'YYYY-MM-DD' -> [yıl, ay, gün]; geçersizse null. */
export function parseDateKey(s: string | undefined | null): [number, number, number] | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s ?? "");
  if (!m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const check = new Date(Date.UTC(y, mo - 1, d));
  return check.getUTCMonth() === mo - 1 && check.getUTCDate() === d ? [y, mo, d] : null;
}

/** Bir tarihe gün ekler (takvim günü olarak, saat diliminden bağımsız). */
export function addDays([y, m, d]: [number, number, number], n: number): [number, number, number] {
  const t = new Date(Date.UTC(y, m - 1, d + n));
  return [t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate()];
}

export const keyOf = ([y, m, d]: [number, number, number]) =>
  `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;

/** Verilen günün haftasının pazartesisi. */
export function mondayOf(day: [number, number, number]): [number, number, number] {
  const dow = new Date(Date.UTC(day[0], day[1] - 1, day[2])).getUTCDay(); // 0 = pazar
  return addDays(day, dow === 0 ? -6 : 1 - dow);
}

export function duration(startIso: string, endIso: string): string {
  const mins = Math.round((new Date(endIso).getTime() - new Date(startIso).getTime()) / 60000);
  const d = Math.floor(mins / 1440);
  const h = Math.floor((mins % 1440) / 60);
  const m = mins % 60;
  return [d && `${d} gün`, h && `${h} saat`, m && `${m} dk`].filter(Boolean).join(" ") || "0 dk";
}

export function formatPhone(phone: string | null): string {
  if (!phone) return "Telefon yok";
  const m = /^\+90(\d{3})(\d{3})(\d{2})(\d{2})$/.exec(phone);
  return m ? `+90 ${m[1]} ${m[2]} ${m[3]} ${m[4]}` : phone;
}

export const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p.charAt(0).toLocaleUpperCase("tr"))
    .join("");
