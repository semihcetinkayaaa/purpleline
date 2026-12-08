import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { NewIncidentForm } from "@/components/incident";
import { getIncidents, getMembers, type Incident, type IncidentFilter } from "@/lib/api";
import { INCIDENT_SEVERITY, INCIDENT_STATUS, duration, fmtDateTime } from "@/lib/format";
import { loadTeam } from "@/lib/team";

export const metadata: Metadata = { title: "Arızalar" };

const FILTERS: { value: IncidentFilter; label: string }[] = [
  { value: "aktif", label: "Süren" },
  { value: "open", label: "Açık" },
  { value: "investigating", label: "İnceleniyor" },
  { value: "resolved", label: "Çözüldü" },
  { value: "closed", label: "Kapandı" },
  { value: "hepsi", label: "Tümü" },
];

export default function IncidentsPage({ params, searchParams }: PageProps<"/ekipler/[slug]/arizalar">) {
  return (
    <Suspense fallback={<div className="h-96 animate-pulse rounded-2xl bg-card" />}>
      <Incidents params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function Incidents({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { slug } = await params;
  const sp = await searchParams;
  const durum = (FILTERS.find((f) => f.value === sp.durum)?.value ?? "aktif") as IncidentFilter;
  const { token, team } = await loadTeam(slug, `/ekipler/${slug}/arizalar`);
  const [page, members] = await Promise.all([getIncidents(token, slug, durum), getMembers(token, slug)]);
  const tz = team.timezone;
  const base = `/ekipler/${slug}/arizalar`;
  const c = page.counts;
  const count = (f: IncidentFilter) =>
    f === "aktif" ? c.open + c.investigating : f === "hepsi" ? c.open + c.investigating + c.resolved + c.closed : c[f];

  return (
    <div className="flex flex-col gap-5">
      <details className="card group" open={count("hepsi") === 0}>
        <summary className="flex cursor-pointer list-none items-center justify-between font-semibold">
          <span>Yeni arıza aç</span>
          <span className="text-sm font-normal text-muted group-open:hidden">+ Aç</span>
        </summary>
        <div className="mt-4">
          <p className="mb-3 text-sm text-muted">
            Bir alarmdan açmak için alarmın ayrıntısındaki <b>Bu alarmdan arıza aç</b> düğmesini kullanın; alarm bilgileri
            otomatik gelir.
          </p>
          <NewIncidentForm slug={slug} members={members} />
        </div>
      </details>

      <nav className="flex flex-wrap gap-1.5" aria-label="Duruma göre">
        {FILTERS.map((f) => {
          const active = f.value === durum;
          return (
            <Link
              key={f.value}
              href={f.value === "aktif" ? base : `${base}?durum=${f.value}`}
              className={`rounded-full border px-3 py-1 text-sm ${active ? "border-brand bg-brand text-brand-foreground" : "border-line hover:border-brand"}`}
            >
              {f.label} <span className={active ? "" : "text-muted"}>{count(f.value)}</span>
            </Link>
          );
        })}
      </nav>

      {page.items.length === 0 ? (
        <div className="card text-center text-sm text-muted">
          {durum === "aktif" ? "Şu an süren bir arıza yok." : "Bu filtreye uyan arıza yok."}
        </div>
      ) : (
        <ul className="flex flex-col gap-2">
          {page.items.map((i) => (
            <li key={i.id}>
              <IncidentRow incident={i} tz={tz} href={`${base}/${i.id}`} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function IncidentRow({ incident: i, tz, href }: { incident: Incident; tz: string; href: string }) {
  const st = INCIDENT_STATUS[i.status];
  const sev = INCIDENT_SEVERITY[i.severity];
  const live = i.status === "open" || i.status === "investigating";
  return (
    <Link href={href} className="flex flex-col gap-2 rounded-xl border border-line p-4 transition hover:border-brand sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ${sev.cls}`}>{sev.label}</span>
          <span className="truncate font-semibold">
            #{i.id} {i.title}
          </span>
        </div>
        <p className="mt-1 text-sm text-muted">
          {fmtDateTime(i.started_at, tz)} · {live ? `${duration(i.started_at, new Date().toISOString())} sürüyor` : i.resolved_at ? `${duration(i.started_at, i.resolved_at)} sürdü` : ""}
          {i.commander ? ` · Yönetici: ${i.commander.name}` : ""}
        </p>
        <p className="mt-1 text-xs text-muted">
          {i.participant_count} katılımcı{i.joined_count > 0 ? ` · ${i.joined_count} kişi kriz hattında` : ""}
          {i.alarm_count > 0 ? ` · ${i.alarm_count} alarm` : ""}
        </p>
      </div>
      <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold ${st.cls}`}>{st.label}</span>
    </Link>
  );
}
