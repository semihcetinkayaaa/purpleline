import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import * as actions from "@/app/actions";
import {
  ActionButton,
  AddParticipantForm,
  AutoRefresh,
  IncidentEditForm,
  NoteForm,
  ReportForm,
} from "@/components/incident";
import { ApiError, getIncident, getMembers, type IncidentDetail, type IncidentParticipant } from "@/lib/api";
import {
  ALARM_STATUS,
  INCIDENT_SEVERITY,
  INCIDENT_STATUS,
  PARTICIPANT_STATUS,
  SEVERITY,
  duration,
  fmtDateTime,
  fmtTime,
} from "@/lib/format";
import { loadTeam } from "@/lib/team";

export const metadata: Metadata = { title: "Arıza" };

export default function IncidentPage({ params }: PageProps<"/ekipler/[slug]/arizalar/[id]">) {
  return (
    <Suspense fallback={<div className="h-96 animate-pulse rounded-2xl bg-card" />}>
      <IncidentView params={params} />
    </Suspense>
  );
}

const EVENT_DOT: Record<string, string> = {
  created: "bg-danger",
  status: "bg-brand",
  joined: "bg-secondary",
  left: "bg-muted",
  declined: "bg-warn",
  unreached: "bg-danger",
  call: "bg-brand",
  note: "bg-foreground",
};

async function IncidentView({ params }: { params: Promise<{ slug: string; id: string }> }) {
  const { slug, id } = await params;
  const incidentId = Number(id);
  if (!Number.isInteger(incidentId) || incidentId <= 0) notFound();
  const { token, team, user, isAdmin } = await loadTeam(slug, `/ekipler/${slug}/arizalar/${id}`);
  let i: IncidentDetail;
  try {
    i = await getIncident(token, slug, incidentId);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  const members = await getMembers(token, slug);
  const tz = team.timezone;
  const st = INCIDENT_STATUS[i.status];
  const sev = INCIDENT_SEVERITY[i.severity];
  const live = i.status === "open" || i.status === "investigating";
  const lineActive = i.participants.some((p) => p.status === "calling" || p.status === "joined");
  const callable = i.participants.filter((p) => p.status !== "joined" && p.status !== "calling");
  const me = i.participants.find((p) => p.user_id === user.id);
  const candidates = members.filter((m) => !i.participants.some((p) => p.user_id === m.user_id));
  const set = (s: typeof i.status) => actions.setIncidentStatusAction.bind(null, slug, i.id, s);

  return (
    <div className="flex flex-col gap-6">
      <AutoRefresh seconds={4} active={live && lineActive} />
      <Link href={`/ekipler/${slug}/arizalar`} className="text-sm text-muted hover:text-foreground">
        ← Arızalar
      </Link>

      {/* ------------------------------------------------ başlık ve durum */}
      <section className="card flex flex-col gap-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ${sev.cls}`} title={sev.hint}>
                {sev.label}
              </span>
              <h2 className="text-xl font-bold">
                #{i.id} {i.title}
              </h2>
            </div>
            <p className="mt-1 text-sm text-muted">
              Başladı: {fmtDateTime(i.started_at, tz)} ·{" "}
              {live
                ? `${duration(i.started_at, new Date().toISOString())} sürüyor`
                : i.resolved_at
                  ? `${duration(i.started_at, i.resolved_at)} sürdü`
                  : ""}
              {i.closed_at ? ` · Kapandı: ${fmtDateTime(i.closed_at, tz)}` : ""}
            </p>
            <p className="mt-0.5 text-sm">
              Arıza yöneticisi: <b>{i.commander ? i.commander.name : "atanmamış"}</b>
            </p>
          </div>
          <span className={`rounded-full px-3 py-1 text-sm font-semibold ${st.cls}`}>{st.label}</span>
        </div>
        {i.summary && <p className="whitespace-pre-line text-sm">{i.summary}</p>}
        <div className="flex flex-wrap gap-2 border-t border-line pt-3">
          {i.status === "open" && <ActionButton action={set("investigating")} label="İncelemeye al" />}
          {live && <ActionButton action={set("resolved")} label="Çözüldü olarak işaretle" className="btn" />}
          {i.status === "resolved" && (
            <ActionButton
              action={set("closed")}
              label="Arızayı kapat"
              className="btn"
              confirm="Arıza kapatılsın mı? Kapanış raporunu doldurduğunuzdan emin olun."
            />
          )}
          {!live && <ActionButton action={set("investigating")} label="Yeniden aç" />}
        </div>
      </section>

      {/* ------------------------------------------------ kriz hattı */}
      <section className="card flex flex-col gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="text-lg font-semibold">Kriz hattı</h3>
            <p className="text-sm text-muted">
              SERA katılımcıları telefonla arar, arızayı anlatır ve kabul edenleri ortak telefon hattına bağlar.
              {lineActive && " Bu sayfa birkaç saniyede bir kendini yeniler."}
            </p>
          </div>
          {i.bridge_available && live && (
            <div className="flex flex-wrap gap-2">
              {me && me.status !== "joined" && me.status !== "calling" && (
                <ActionButton
                  action={actions.callParticipantsAction.bind(null, slug, i.id, [me.id], true)}
                  label="Beni hemen bağla"
                  pendingLabel="Aranıyor…"
                />
              )}
              {callable.length > 0 && (
                <ActionButton
                  action={actions.callParticipantsAction.bind(null, slug, i.id, null, false)}
                  label={`SERA ile çağır (${callable.length} kişi)`}
                  pendingLabel="Çağrılıyor…"
                  className="btn"
                  confirm={`${callable.map((p) => p.name).join(", ")} telefonla aranacak. Devam edilsin mi?`}
                />
              )}
            </div>
          )}
        </div>
        {!i.bridge_available && (
          <p className="alert-error">
            Kriz hattı bu sunucuda ayarlı değil. Yönetici: Purpleline API ortam değişkenlerine SERA_URL, SERA_API_TOKEN ve
            PUBLIC_API_URL eklenmeli.
          </p>
        )}
        <ul className="flex flex-col divide-y divide-line">
          {i.participants.map((p) => (
            <li key={p.id}>
              <ParticipantRow p={p} slug={slug} incidentId={i.id} tz={tz} canCall={i.bridge_available && live} />
            </li>
          ))}
        </ul>
        {live && (
          <div className="border-t border-line pt-4">
            <p className="mb-2 text-sm font-medium">Katılımcı ekle</p>
            <AddParticipantForm slug={slug} incidentId={i.id} candidates={candidates} />
          </div>
        )}
      </section>

      {/* ------------------------------------------------ zaman çizelgesi */}
      <section className="card flex flex-col gap-4">
        <h3 className="text-lg font-semibold">Zaman çizelgesi</h3>
        <NoteForm slug={slug} incidentId={i.id} />
        <ol className="relative flex flex-col gap-3 border-l-2 border-line pl-5">
          {i.events.map((e) => (
            <li key={e.id} className="relative">
              <span className={`absolute -left-[27px] top-1.5 size-3 rounded-full border-2 border-background ${EVENT_DOT[e.kind] ?? "bg-muted"}`} />
              <p className="text-sm">
                <span className="mr-2 text-xs text-muted">{fmtTime(e.at, tz)}</span>
                {e.kind === "note" ? <span className="font-medium">{e.text}</span> : e.text}
                {e.actor && <span className="text-xs text-muted"> · {e.actor}</span>}
              </p>
            </li>
          ))}
        </ol>
      </section>

      {/* ------------------------------------------------ bağlı alarmlar */}
      <section className="card flex flex-col gap-3">
        <h3 className="text-lg font-semibold">Bağlı alarmlar</h3>
        {i.alarms.length === 0 ? (
          <p className="text-sm text-muted">
            Bağlı alarm yok. Bir alarmı bağlamak için alarmın ayrıntısında <b>Bu alarmdan arıza aç</b> yerine bu arızayı
            seçebilirsiniz.
          </p>
        ) : (
          <ul className="flex flex-col gap-2">
            {i.alarms.map((a) => {
              const as = ALARM_STATUS[a.status];
              const asev = SEVERITY[a.severity] ?? SEVERITY.bilgi;
              return (
                <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-3">
                  <Link href={`/ekipler/${slug}/alarmlar/${a.id}`} className="min-w-0 hover:text-brand">
                    <span className={`mr-2 rounded px-1.5 py-0.5 text-xs font-semibold ${asev.cls}`}>{asev.label}</span>
                    <span className="font-medium">{a.name}</span>
                    <span className="ml-2 text-xs text-muted">{fmtDateTime(a.started_at, tz)}</span>
                  </Link>
                  <div className="flex items-center gap-2">
                    <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${as.cls}`}>{as.label}</span>
                    <ActionButton action={actions.unlinkAlarmAction.bind(null, slug, i.id, a.id)} label="Ayır" className="btn-danger" />
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {/* ------------------------------------------------ kapanış raporu */}
      <details className="card" open={i.status === "resolved"}>
        <summary className="cursor-pointer text-lg font-semibold">
          Kapanış raporu{" "}
          {i.root_cause ? <span className="text-sm font-normal text-secondary">· dolduruldu</span> : <span className="text-sm font-normal text-muted">· boş</span>}
        </summary>
        <div className="mt-4">
          <ReportForm slug={slug} incident={i} />
        </div>
      </details>

      <details className="card">
        <summary className="cursor-pointer text-lg font-semibold">Arıza bilgilerini düzenle</summary>
        <div className="mt-4 flex flex-col gap-6">
          <IncidentEditForm slug={slug} incident={i} members={members} />
          {isAdmin && (
            <div className="border-t border-line pt-4">
              <ActionButton
                action={actions.deleteIncidentAction.bind(null, slug, i.id)}
                label="Arızayı sil"
                className="btn-danger"
                confirm="Arıza ve zaman çizelgesi kalıcı olarak silinsin mi? Bağlı alarmlar silinmez."
              />
            </div>
          )}
        </div>
      </details>
    </div>
  );
}

function ParticipantRow({
  p,
  slug,
  incidentId,
  tz,
  canCall,
}: {
  p: IncidentParticipant;
  slug: string;
  incidentId: number;
  tz: string;
  canCall: boolean;
}) {
  const ps = PARTICIPANT_STATUS[p.status];
  const busy = p.status === "calling" || p.status === "joined";
  const when =
    p.status === "joined" && p.joined_at
      ? `${fmtTime(p.joined_at, tz)} itibarıyla hatta`
      : p.status === "left" && p.left_at
        ? `${fmtTime(p.left_at, tz)}'de ayrıldı`
        : p.called_at
          ? `Son arama ${fmtTime(p.called_at, tz)}`
          : null;
  return (
    <div className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <p className="font-medium">
          {p.name}
          {p.role && <span className="text-sm font-normal text-muted"> · {p.role}</span>}
          {p.status === "joined" && p.muted && <span className="ml-2 text-xs text-warn">🔇 sessizde</span>}
        </p>
        <p className="text-xs text-muted">
          {[p.phone ?? "Telefon yok", when, p.note].filter(Boolean).join(" · ")}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${ps.cls} ${p.status === "calling" ? "animate-pulse" : ""}`}>
          {ps.label}
        </span>
        {canCall && !busy && p.has_phone && (
          <ActionButton
            action={actions.callParticipantsAction.bind(null, slug, incidentId, [p.id], false)}
            label={p.status === "added" ? "Çağır" : "Tekrar çağır"}
            pendingLabel="Aranıyor…"
          />
        )}
        {p.status === "joined" && (
          <>
            <ActionButton
              action={actions.bridgeControlAction.bind(null, slug, incidentId, p.id, p.muted ? "unmute" : "mute")}
              label={p.muted ? "Sesini aç" : "Sessize al"}
            />
            <ActionButton
              action={actions.bridgeControlAction.bind(null, slug, incidentId, p.id, "remove")}
              label="Hattan çıkar"
              className="btn-danger"
              confirm={`${p.name} kriz hattından çıkarılsın mı?`}
            />
          </>
        )}
        {!busy && p.role !== "Arıza yöneticisi" && (
          <ActionButton
            action={actions.removeParticipantAction.bind(null, slug, incidentId, p.id)}
            label="Çıkar"
            className="btn-danger"
          />
        )}
      </div>
    </div>
  );
}
