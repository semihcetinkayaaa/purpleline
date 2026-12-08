import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { LinkToIncidentForm, OpenFromAlarm } from "@/components/incident";
import { ApiError, getAlarm, getIncidents } from "@/lib/api";
import { ALARM_STATUS, CALL_RESULT_LABEL, OUTCOME_LABEL, SEVERITY, fmtDateTime, seconds } from "@/lib/format";
import { loadTeam } from "@/lib/team";

export const metadata: Metadata = { title: "Alarm ayrıntısı" };

export default function AlarmPage({ params }: PageProps<"/ekipler/[slug]/alarmlar/[id]">) {
  return (
    <Suspense fallback={<div className="h-96 animate-pulse rounded-2xl bg-card" />}>
      <AlarmDetailView params={params} />
    </Suspense>
  );
}

const OUTCOME_DOT: Record<string, string> = {
  acknowledged: "bg-secondary",
  escalated: "bg-warn",
  unreached: "bg-danger",
};

async function AlarmDetailView({ params }: { params: Promise<{ slug: string; id: string }> }) {
  const { slug, id } = await params;
  const alarmId = Number(id);
  if (!Number.isInteger(alarmId) || alarmId <= 0) notFound();
  const { token, team } = await loadTeam(slug, `/ekipler/${slug}/alarmlar/${id}`);
  let a;
  try {
    a = await getAlarm(token, slug, alarmId);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  const active = a.incident_id ? null : await getIncidents(token, slug, "aktif");
  const tz = team.timezone;
  const st = ALARM_STATUS[a.status];
  const sev = SEVERITY[a.severity] ?? SEVERITY.bilgi;

  return (
    <div className="flex flex-col gap-6">
      <Link href={`/ekipler/${slug}/alarmlar`} className="text-sm text-muted hover:text-foreground">
        ← Alarmlar
      </Link>

      <section className="card flex flex-col gap-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ${sev.cls}`}>{sev.label}</span>
              <h2 className="text-xl font-bold">{a.name}</h2>
            </div>
            <p className="mt-1 text-sm text-muted">Tetiklendi: {fmtDateTime(a.started_at, tz)}</p>
          </div>
          <span className={`rounded-full px-3 py-1 text-sm font-semibold ${st.cls}`}>{st.label}</span>
        </div>
        {a.summary && <p className="text-sm">{a.summary}</p>}
        {a.acknowledged_by && a.acknowledged_at && (
          <p className="text-sm text-secondary">
            <b>{a.acknowledged_by}</b> üstlendi · {fmtDateTime(a.acknowledged_at, tz)}
          </p>
        )}
        {a.status === "unreached" && <p className="text-sm font-semibold text-danger">Arama sırasındaki kimseye ulaşılamadı.</p>}
        <div className="flex flex-col gap-3 border-t border-line pt-3">
          {a.incident_id ? (
            <Link href={`/ekipler/${slug}/arizalar/${a.incident_id}`} className="text-sm font-semibold text-brand hover:underline">
              Bu alarm #{a.incident_id} numaralı arızanın parçası → Arızaya git
            </Link>
          ) : (
            <>
              <p className="text-sm text-muted">
                Alarm bir arızaya dönüştüyse arıza açın: katılımcıları SERA ile kriz hattına çağırabilir, süreci tek yerden
                yönetebilirsiniz.
              </p>
              <OpenFromAlarm slug={slug} alarmId={a.id} defaultSeverity={a.severity === "kritik" ? "sev1" : "sev2"} />
              <LinkToIncidentForm slug={slug} alarmId={a.id} incidents={(active?.items ?? []).map((x) => ({ id: x.id, title: x.title }))} />
            </>
          )}
        </div>
      </section>

      <section>
        <h3 className="mb-3 text-lg font-semibold">Görüşmeler ({a.calls.length})</h3>
        {a.calls.length === 0 ? (
          <p className="card text-sm text-muted">Henüz görüşme sonucu gelmedi.</p>
        ) : (
          <ol className="relative flex flex-col gap-4 border-l-2 border-line pl-6">
            {a.calls.map((c) => (
              <li key={c.seq} className="relative">
                <span className={`absolute -left-[33px] top-1.5 size-4 rounded-full border-2 border-background ${OUTCOME_DOT[c.outcome]}`} />
                <div className="rounded-xl border border-line p-4">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <p className="font-semibold">
                      {c.seq}. {c.person_name} <span className="text-sm font-normal text-muted">· {c.role}</span>
                    </p>
                    <span className="text-xs text-muted">{fmtDateTime(c.called_at, tz)}</span>
                  </div>
                  <p className="mt-1 text-sm">
                    <b>{OUTCOME_LABEL[c.outcome]}</b>
                    {c.reason ? ` – ${c.reason}` : ""}
                  </p>
                  <p className="mt-0.5 text-xs text-muted">
                    {[c.call_result && `Telefon: ${CALL_RESULT_LABEL[c.call_result] ?? c.call_result}`, c.duration_secs != null && `Süre: ${seconds(c.duration_secs)}`]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                  {c.summary && (
                    <div className="mt-3 rounded-lg bg-card p-3 text-sm">
                      <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">Görüşme özeti</p>
                      <p className="whitespace-pre-line">{c.summary}</p>
                    </div>
                  )}
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}
