// Backend (Purpleline API) ile konuşan yardımcılar.
// Sadece sunucu tarafında (Server Component / Server Action) kullanılır; API_URL ve oturum
// anahtarı tarayıcıya hiç gönderilmez.

export type Role = "owner" | "admin" | "member";
export type Level = 1 | 2;

export type User = { id: number; name: string; email: string; phone: string | null; created_at: string };
export type AuthResult = { token: string; expires_at: string; user: User };

export type Team = {
  id: number;
  name: string;
  slug: string;
  timezone: string;
  leader: { user_id: number; name: string; phone: string | null } | null;
  my_role: Role;
  member_count: number;
  created_at: string;
};

export type Member = {
  user_id: number;
  name: string;
  email: string;
  phone: string | null;
  role: Role;
  joined_at: string;
};

export type Shift = {
  id: number;
  level: Level;
  starts_at: string;
  ends_at: string;
  note: string | null;
  person: { user_id: number; name: string; phone: string | null };
};

export type OnCall = {
  at: string;
  timezone: string;
  primary: Shift | null;
  secondary: Shift | null;
  upcoming: Shift[];
};

export type Gap = { starts_at: string; ends_at: string };

export type ApiToken = {
  id: number;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked: boolean;
  can_write_alarms: boolean;
  can_manage_shifts: boolean;
  can_manage_incidents: boolean;
};

export type TokenPermission = "can_write_alarms" | "can_manage_shifts" | "can_manage_incidents";

export type AlarmStatus = "calling" | "acknowledged" | "unreached";
export type CallOutcome = "acknowledged" | "escalated" | "unreached";

export type AlarmCall = {
  seq: number;
  person_name: string;
  role: string;
  outcome: CallOutcome;
  reason: string | null;
  call_result: string | null;
  duration_secs: number | null;
  summary: string | null;
  called_at: string;
};

export type Alarm = {
  id: number;
  name: string;
  severity: string;
  summary: string | null;
  status: AlarmStatus;
  started_at: string;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  call_count: number;
  last_call: AlarmCall | null;
  incident_id: number | null;
};

export type AlarmDetail = Alarm & { calls: AlarmCall[] };

export type IncidentSeverity = "sev1" | "sev2" | "sev3";
export type IncidentStatus = "open" | "investigating" | "resolved" | "closed";
export type IncidentFilter = "aktif" | "hepsi" | IncidentStatus;
export type ParticipantStatus = "added" | "calling" | "joined" | "left" | "declined" | "unreached";

export type Incident = {
  id: number;
  title: string;
  severity: IncidentSeverity;
  status: IncidentStatus;
  summary: string | null;
  commander: { id: number; name: string } | null;
  started_at: string;
  resolved_at: string | null;
  closed_at: string | null;
  participant_count: number;
  joined_count: number;
  alarm_count: number;
};

export type IncidentParticipant = {
  id: number;
  user_id: number;
  name: string;
  phone: string | null;
  has_phone: boolean;
  role: string | null;
  status: ParticipantStatus;
  note: string | null;
  muted: boolean;
  called_at: string | null;
  joined_at: string | null;
  left_at: string | null;
};

export type IncidentEvent = { id: number; kind: string; text: string; actor: string | null; at: string };

export type IncidentDetail = Incident & {
  root_cause: string | null;
  resolution: string | null;
  follow_ups: string | null;
  participants: IncidentParticipant[];
  events: IncidentEvent[];
  alarms: { id: number; name: string; severity: string; status: AlarmStatus; started_at: string }[];
  bridge_available: boolean;
};

export type IncidentPage = { items: Incident[]; total: number; counts: Record<IncidentStatus, number> };
export type IncidentPatch = Partial<{
  title: string;
  severity: IncidentSeverity;
  status: IncidentStatus;
  summary: string;
  commander_id: number;
  root_cause: string;
  resolution: string;
  follow_ups: string;
}>;
export type AlarmPage = { items: Alarm[]; total: number; counts: Record<AlarmStatus, number> };
export type AlarmSort = "yeni" | "eski" | "onem";
export type AlarmFilter = "hepsi" | AlarmStatus;

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

const API_URL = (process.env.API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

async function send(path: string, init: RequestInit & { token?: string } = {}): Promise<Response> {
  const { token, ...rest } = init;
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...rest,
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...rest.headers,
      },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(503, "Purpleline sunucusuna şu an ulaşılamıyor. Lütfen biraz sonra tekrar deneyin.");
  }
  if (!res.ok) {
    let message = "Beklenmeyen bir hata oluştu.";
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail)) {
        // Pydantic doğrulama hatası: ilk mesajı göster ("Value error, " önekini at)
        const first = body.detail[0]?.msg;
        message = typeof first === "string" ? first.replace(/^Value error, /, "") : "Lütfen bilgileri kontrol edin.";
      }
    } catch {}
    throw new ApiError(res.status, message);
  }
  return res;
}

async function json<T>(path: string, init: RequestInit & { token?: string } = {}): Promise<T> {
  return (await send(path, init)).json() as Promise<T>;
}

const body = (data: unknown) => JSON.stringify(data);
const q = (params: Record<string, string | undefined>) => {
  const s = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]).toString();
  return s ? `?${s}` : "";
};
const t = (slug: string) => `/teams/${encodeURIComponent(slug)}`;

// --------------------------------------------------------------------------- üyelik

export const register = (data: { name: string; email: string; password: string; phone?: string | null }) =>
  json<AuthResult>("/auth/register", { method: "POST", body: body(data) });
export const login = (data: { email: string; password: string }) =>
  json<AuthResult>("/auth/login", { method: "POST", body: body(data) });
export const logout = (token: string) => send("/auth/logout", { method: "POST", token });
export const getMe = (token: string) => json<User>("/auth/me", { token });
export const updateMe = (token: string, data: { name?: string; phone?: string | null; clear_phone?: boolean }) =>
  json<User>("/auth/me", { method: "PATCH", token, body: body(data) });
export const changePassword = (token: string, data: { current_password: string; new_password: string }) =>
  send("/auth/password", { method: "POST", token, body: body(data) });

// --------------------------------------------------------------------------- ekipler

export const getTeams = (token: string) => json<Team[]>("/teams", { token });
export const createTeam = (token: string, data: { name: string; slug?: string | null }) =>
  json<Team>("/teams", { method: "POST", token, body: body(data) });
export const getTeam = (token: string, slug: string) => json<Team>(t(slug), { token });
export const updateTeam = (
  token: string,
  slug: string,
  data: { name?: string; timezone?: string; leader_user_id?: number; clear_leader?: boolean },
) =>
  json<Team>(t(slug), { method: "PATCH", token, body: body(data) });
export const deleteTeam = (token: string, slug: string) => send(t(slug), { method: "DELETE", token });

export const getMembers = (token: string, slug: string) => json<Member[]>(`${t(slug)}/members`, { token });
export const addMember = (token: string, slug: string, data: { email: string; role: Role }) =>
  json<Member>(`${t(slug)}/members`, { method: "POST", token, body: body(data) });
export const changeRole = (token: string, slug: string, userId: number, role: Role) =>
  json<Member>(`${t(slug)}/members/${userId}`, { method: "PATCH", token, body: body({ role }) });
export const removeMember = (token: string, slug: string, userId: number) =>
  send(`${t(slug)}/members/${userId}`, { method: "DELETE", token });

// --------------------------------------------------------------------------- nöbet

export const getShifts = (token: string, slug: string, start?: string, end?: string) =>
  json<Shift[]>(`${t(slug)}/shifts${q({ start, end })}`, { token });
export const getShift = (token: string, slug: string, id: number) => json<Shift>(`${t(slug)}/shifts/${id}`, { token });
export const getOnCall = (token: string, slug: string) => json<OnCall>(`${t(slug)}/oncall`, { token });
export const getGaps = (token: string, slug: string, start?: string, end?: string) =>
  json<Gap[]>(`${t(slug)}/gaps${q({ start, end })}`, { token });

export type ShiftInput = { user_id: number; starts_at: string; ends_at: string; level: Level; note: string | null };
export const createShift = (token: string, slug: string, data: ShiftInput) =>
  json<Shift>(`${t(slug)}/shifts`, { method: "POST", token, body: body(data) });
export const updateShift = (token: string, slug: string, id: number, data: Partial<ShiftInput>) =>
  json<Shift>(`${t(slug)}/shifts/${id}`, { method: "PATCH", token, body: body(data) });
export const deleteShift = (token: string, slug: string, id: number) =>
  send(`${t(slug)}/shifts/${id}`, { method: "DELETE", token });

// --------------------------------------------------------------------------- entegrasyon anahtarları

export const getTokens = (token: string, slug: string) => json<ApiToken[]>(`${t(slug)}/tokens`, { token });
export const createToken = (token: string, slug: string, name: string, perms: Partial<Record<TokenPermission, boolean>>) =>
  json<ApiToken & { token: string }>(`${t(slug)}/tokens`, {
    method: "POST",
    token,
    body: body({ name, ...perms }),
  });
export const updateToken = (token: string, slug: string, id: number, perm: TokenPermission, value: boolean) =>
  json<ApiToken>(`${t(slug)}/tokens/${id}`, { method: "PATCH", token, body: body({ [perm]: value }) });

// --------------------------------------------------------------------------- alarm geçmişi

export const ALARM_PAGE_SIZE = 25;
export const getAlarms = (token: string, slug: string, opts: { durum: AlarmFilter; sirala: AlarmSort; offset: number }) =>
  json<AlarmPage>(
    `${t(slug)}/alarms${q({ durum: opts.durum, sirala: opts.sirala, offset: String(opts.offset), limit: String(ALARM_PAGE_SIZE) })}`,
    { token },
  );
export const getAlarm = (token: string, slug: string, id: number) => json<AlarmDetail>(`${t(slug)}/alarms/${id}`, { token });
export const revokeToken = (token: string, slug: string, id: number) =>
  send(`${t(slug)}/tokens/${id}`, { method: "DELETE", token });

// --------------------------------------------------------------------------- arıza süreçleri

const inc = (slug: string, id?: number) => `${t(slug)}/incidents${id ? `/${id}` : ""}`;

export const getIncidents = (token: string, slug: string, durum: IncidentFilter) =>
  json<IncidentPage>(`${inc(slug)}${q({ durum })}`, { token });
export const getIncident = (token: string, slug: string, id: number) => json<IncidentDetail>(inc(slug, id), { token });
export const createIncident = (
  token: string,
  slug: string,
  data: { title?: string; severity: IncidentSeverity; summary?: string; alarm_id?: number; commander_id?: number },
) => json<IncidentDetail>(inc(slug), { method: "POST", token, body: body(data) });
export const updateIncident = (token: string, slug: string, id: number, data: IncidentPatch) =>
  json<IncidentDetail>(inc(slug, id), { method: "PATCH", token, body: body(data) });
export const deleteIncident = (token: string, slug: string, id: number) =>
  send(inc(slug, id), { method: "DELETE", token });
export const addIncidentNote = (token: string, slug: string, id: number, text: string) =>
  json<IncidentDetail>(`${inc(slug, id)}/notes`, { method: "POST", token, body: body({ text }) });
export const addIncidentParticipant = (token: string, slug: string, id: number, data: { user_id: number; role?: string }) =>
  json<IncidentDetail>(`${inc(slug, id)}/participants`, { method: "POST", token, body: body(data) });
export const removeIncidentParticipant = (token: string, slug: string, id: number, pid: number) =>
  json<IncidentDetail>(`${inc(slug, id)}/participants/${pid}`, { method: "DELETE", token });
export const linkIncidentAlarm = (token: string, slug: string, id: number, alarmId: number) =>
  json<IncidentDetail>(`${inc(slug, id)}/alarms/${alarmId}`, { method: "POST", token });
export const unlinkIncidentAlarm = (token: string, slug: string, id: number, alarmId: number) =>
  json<IncidentDetail>(`${inc(slug, id)}/alarms/${alarmId}`, { method: "DELETE", token });
export const callIncidentParticipants = (
  token: string,
  slug: string,
  id: number,
  data: { participant_ids?: number[]; direct?: boolean },
) => json<IncidentDetail>(`${inc(slug, id)}/call`, { method: "POST", token, body: body(data) });
export const bridgeControl = (token: string, slug: string, id: number, pid: number, action: "mute" | "unmute" | "remove") =>
  json<IncidentDetail>(`${inc(slug, id)}/participants/${pid}/bridge`, { method: "POST", token, body: body({ action }) });
