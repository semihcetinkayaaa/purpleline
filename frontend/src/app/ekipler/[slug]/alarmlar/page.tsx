import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { ALARM_PAGE_SIZE, getAlarms, type Alarm, type AlarmFilter, type AlarmSort } from "@/lib/api";
import { ALARM_STATUS, CALL_RESULT_LABEL, SEVERITY, fmtDateTime } from "@/lib/format";
import { loadTeam } from "@/lib/team";

export const metadata: Metadata = { title: "Alarmlar" };

const FILTERS: { value: AlarmFilter; label: string }[] = [
  { value: "hepsi", label: "Tümü" },
  { value: "calling", label: "Aranıyor" },
  { value: "acknowledged", label: "Üstlenildi" },
  { value: "unreached", label: "Ulaşılamadı" },
];
const SORTS: { value: AlarmSort; label: string }[] = [
  { value: "yeni", label: "En yeni" },
  { value: "eski", label: "En eski" },
  { value: "onem", label: "Önem" },
];

export default function AlarmsPage({ params, searchParams }: PageProps<"/ekipler/[slug]/alarmlar">) {
  return (
    <Suspense fallback={<div className="h-96 animate-pulse rounded-2xl bg-card" />}>
      <Alarms params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function Alarms({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { slug } = await params;
  const sp = await searchParams;
  const durum = (FILTERS.find((f) => f.value === sp.durum)?.value ?? "hepsi") as AlarmFilter;
  const sirala = (SORTS.find((s) => s.value === sp.sirala)?.value ?? "yeni") as AlarmSort;
  const sayfa = Math.max(1, Number.parseInt(typeof sp.sayfa === "string" ? sp.sayfa : "1", 10) || 1);
  const { token, team } = await loadTeam(slug, `/ekipler/${slug}/alarmlar`);
  const page = await getAlarms(token, slug, { durum, sirala, offset: (sayfa - 1) * ALARM_PAGE_SIZE });
  const tz = team.timezone;
  const base = `/ekipler/${slug}/alarmlar`;
  const link = (over: Partial<{ durum: string; sirala: string; sayfa: number }>) => {
    const p = new URLSearchParams();
    const v = { durum, sirala, sayfa: 1, ...over };
    if (v.durum !== "hepsi") p.set("durum", v.durum);
    if (v.sirala !== "yeni") p.set("sirala", v.sirala);
    if (v.sayfa > 1) p.set("sayfa", String(v.sayfa));
    const s = p.toString();
    return s ? `${base}?${s}` : base;
  };
  const all = page.counts.calling + page.counts.acknowledged + page.counts.unreached;
  const pages = Math.max(1, Math.ceil(page.total / ALARM_PAGE_SIZE));

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <nav className="flex flex-wrap gap-1.5" aria-label="Duruma göre">
          {FILTERS.map((f) => {
            const n = f.value === "hepsi" ? all : page.counts[f.value];
            const active = f.value === durum;
            return (
              <Link
                key={f.value}
                href={link({ durum: f.value })}
                className={`rounded-full border px-3 py-1 text-sm ${active ? "border-brand bg-brand text-brand-foreground" : "border-line hover:border-brand"}`}
              >
                {f.label} <span className={active ? "" : "text-muted"}>{n}</span>
              </Link>
            );
          })}
        </nav>
        <nav className="flex items-center gap-1.5 text-sm" aria-label="Sıralama">
          <span className="text-muted">Sırala:</span>
          {SORTS.map((s) => (
            <Link
              key={s.value}
              href={link({ sirala: s.value })}
              className={`rounded-lg px-2.5 py-1 ${s.value === sirala ? "bg-brand-soft font-semibold text-brand" : "text-muted hover:text-foreground"}`}
            >
              {s.label}
            </Link>
          ))}
        </nav>
      </div>

      {page.items.length === 0 ? (
        <div className="card text-center text-sm text-muted">
          {all === 0
            ? "Henüz alarm kaydı yok. n8n alarm akışı, yazma izni olan bir entegrasyon anahtarıyla bağlandığında alarmlar burada görünür."
            : "Bu filtreye uyan alarm yok."}
        </div>
      ) : (
        <ul className="flex flex-col gap-2">
          {page.items.map((a) => (
            <li key={a.id}>
              <AlarmRow alarm={a} tz={tz} href={`${base}/${a.id}`} />
            </li>
          ))}
        </ul>
      )}

      {pages > 1 && (
        <div className="flex items-center justify-between text-sm">
          {sayfa > 1 ? (
            <Link href={link({ sayfa: sayfa - 1 })} className="btn-ghost">
              ← Önceki
            </Link>
          ) : (
            <span />
          )}
          <span className="text-muted">
            Sayfa {sayfa} / {pages} · {page.total} alarm
          </span>
          {sayfa < pages ? (
            <Link href={link({ sayfa: sayfa + 1 })} className="btn-ghost">
              Sonraki →
            </Link>
          ) : (
            <span />
          )}
        </div>
      )}
    </div>
  );
}

function AlarmRow({ alarm: a, tz, href }: { alarm: Alarm; tz: string; href: string }) {
  const st = ALARM_STATUS[a.status];
  const sev = SEVERITY[a.severity] ?? SEVERITY.bilgi;
  const last = a.last_call;
  return (
    <Link href={href} className="flex flex-col gap-2 rounded-xl border border-line p-4 transition hover:border-brand sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ${sev.cls}`}>{sev.label}</span>
          <span className="truncate font-semibold">{a.name}</span>
        </div>
        <p className="mt-1 text-sm text-muted">
          {fmtDateTime(a.started_at, tz)}
          {a.summary ? ` · ${a.summary}` : ""}
        </p>
        {last && (
          <p className="mt-1 truncate text-xs text-muted">
            {a.call_count} arama · son: {last.person_name} ({last.role}
            {last.call_result ? `, ${CALL_RESULT_LABEL[last.call_result] ?? last.call_result}` : ""})
            {last.reason ? ` – ${last.reason}` : ""}
          </p>
        )}
      </div>
      <div className="flex shrink-0 flex-col items-start gap-1 sm:items-end">
        <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${st.cls}`}>{st.label}</span>
        {a.acknowledged_by && <span className="text-xs text-muted">{a.acknowledged_by}</span>}
      </div>
    </Link>
  );
}
