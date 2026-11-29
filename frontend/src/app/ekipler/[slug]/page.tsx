import Link from "next/link";
import { Suspense } from "react";
import { ShiftForm } from "@/components/forms";
import { getGaps, getMembers, getOnCall, getShifts, type Gap, type Shift } from "@/lib/api";
import {
  LEVEL_LABEL,
  addDays,
  fmtDateTime,
  fmtDay,
  fmtTime,
  formatPhone,
  keyOf,
  localDateKey,
  mondayOf,
  parseDateKey,
  toLocalInput,
  zonedToDate,
  duration,
} from "@/lib/format";
import { loadTeam } from "@/lib/team";

export default function TeamPage({ params, searchParams }: PageProps<"/ekipler/[slug]">) {
  return (
    <Suspense fallback={<div className="h-[32rem] animate-pulse rounded-2xl bg-card" />}>
      <TeamContent params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function TeamContent({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { slug } = await params;
  const sp = await searchParams;
  const { token, team, isAdmin } = await loadTeam(slug, `/ekipler/${slug}`);
  const tz = team.timezone;

  // Gösterilecek hafta: ?hafta=YYYY-MM-DD (o günün haftası), yoksa bu hafta
  const today = parseDateKey(localDateKey(new Date(), tz))!;
  const monday = mondayOf(parseDateKey(typeof sp.hafta === "string" ? sp.hafta : null) ?? today);
  const nextMonday = addDays(monday, 7);
  // Saat dilimi olmadan gönderilir: backend ekibin saat dilimine göre yorumlar
  const weekStart = `${keyOf(monday)}T00:00:00`;
  const weekEnd = `${keyOf(nextMonday)}T00:00:00`;

  // Boşluklar sadece şu andan sonrası için gösterilir (geçmişteki boşluklar uyarı değil)
  const now = new Date();
  const weekEndDate = zonedToDate(...nextMonday, 0, 0, tz);
  const gapFrom = now > zonedToDate(...monday, 0, 0, tz) ? now.toISOString() : weekStart;

  const [onCall, shifts, weekGaps, upcomingGaps, members] = await Promise.all([
    getOnCall(token, slug),
    getShifts(token, slug, weekStart, weekEnd),
    now < weekEndDate ? getGaps(token, slug, gapFrom, weekEnd) : Promise.resolve([]),
    getGaps(token, slug), // şimdiden 14 gün
    isAdmin ? getMembers(token, slug) : Promise.resolve([]),
  ]);

  const days = Array.from({ length: 7 }, (_, i) => addDays(monday, i));
  const base = `/ekipler/${slug}`;

  return (
    <div className="flex flex-col gap-8">
      {/* ---------------------------------------------------------------- şu an */}
      <section className="grid gap-4 md:grid-cols-2">
        <OnCallCard title="Birincil nöbetçi" shift={onCall.primary} tz={tz} accent="brand" />
        <OnCallCard title="Yedek nöbetçi" shift={onCall.secondary} tz={tz} accent="secondary" />
      </section>

      {upcomingGaps.length > 0 && (
        <section className="rounded-2xl bg-danger-soft p-4 text-sm text-danger">
          <p className="font-semibold">Önümüzdeki 14 günde birincil nöbetçisi olmayan {upcomingGaps.length} aralık var:</p>
          <ul className="mt-2 flex flex-col gap-1">
            {upcomingGaps.slice(0, 5).map((g) => (
              <li key={g.starts_at}>
                {fmtDateTime(g.starts_at, tz)} → {fmtDateTime(g.ends_at, tz)} ({duration(g.starts_at, g.ends_at)})
              </li>
            ))}
          </ul>
          {upcomingGaps.length > 5 && <p className="mt-1">… ve {upcomingGaps.length - 5} aralık daha.</p>}
        </section>
      )}

      {/* ---------------------------------------------------------------- haftalık takvim */}
      <section>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">
            Nöbet takvimi{" "}
            <span className="text-sm font-normal text-muted">
              {fmtDay(zonedToDate(...monday, 12, 0, tz), tz)} haftası
            </span>
          </h2>
          <div className="flex gap-2 text-sm">
            <Link href={`${base}?hafta=${keyOf(addDays(monday, -7))}`} className="btn-ghost">
              ← Önceki
            </Link>
            <Link href={base} className="btn-ghost">
              Bu hafta
            </Link>
            <Link href={`${base}?hafta=${keyOf(nextMonday)}`} className="btn-ghost">
              Sonraki →
            </Link>
          </div>
        </div>
        <div className="flex flex-col gap-2">
          {days.map((d) => (
            <DayRow
              key={keyOf(d)}
              day={d}
              isToday={keyOf(d) === keyOf(today)}
              shifts={shifts}
              gaps={weekGaps}
              tz={tz}
              editBase={isAdmin ? `${base}/vardiya` : null}
            />
          ))}
        </div>
      </section>

      {/* ---------------------------------------------------------------- vardiya ekle */}
      {isAdmin && (
        <section className="card">
          <h2 className="text-lg font-semibold">Vardiya ekle</h2>
          <p className="mb-4 mt-1 text-sm text-muted">
            Aynı seviyede vardiyalar çakışamaz. Birinin vardiyası 09:00&apos;da bitiyorsa sonrakini 09:00&apos;da başlatın.
          </p>
          <ShiftForm
            slug={slug}
            members={members}
            timezone={tz}
            initial={{ starts_at: toLocalInput(zonedToDate(...today, 9, 0, tz), tz), ends_at: toLocalInput(zonedToDate(...addDays(today, 1), 9, 0, tz), tz) }}
          />
        </section>
      )}
    </div>
  );
}

function OnCallCard({ title, shift, tz, accent }: { title: string; shift: Shift | null; tz: string; accent: "brand" | "secondary" }) {
  const color = accent === "brand" ? "border-brand bg-brand-soft" : "border-secondary bg-secondary-soft";
  if (!shift) {
    return (
      <div className="card border-dashed">
        <p className="text-xs uppercase tracking-wide text-muted">{title}</p>
        <p className="mt-2 text-lg font-semibold text-danger">Şu an yok</p>
      </div>
    );
  }
  return (
    <div className={`rounded-2xl border-2 p-5 ${color}`}>
      <p className="text-xs uppercase tracking-wide text-muted">{title}</p>
      <p className="mt-2 text-xl font-bold">{shift.person.name}</p>
      {shift.person.phone ? (
        <a href={`tel:${shift.person.phone}`} className="mt-1 inline-block font-mono text-sm underline">
          {formatPhone(shift.person.phone)}
        </a>
      ) : (
        <p className="mt-1 text-sm font-semibold text-danger">Telefon numarası yok, alarm arayamaz</p>
      )}
      <p className="mt-2 text-sm text-muted">
        {fmtDateTime(shift.starts_at, tz)} → {fmtDateTime(shift.ends_at, tz)}
      </p>
      {shift.note && <p className="mt-1 text-sm">“{shift.note}”</p>}
    </div>
  );
}

type Piece = { kind: "shift"; shift: Shift; from: Date; to: Date } | { kind: "gap"; gap: Gap; from: Date; to: Date };

function DayRow({
  day,
  isToday,
  shifts,
  gaps,
  tz,
  editBase,
}: {
  day: [number, number, number];
  isToday: boolean;
  shifts: Shift[];
  gaps: Gap[];
  tz: string;
  editBase: string | null;
}) {
  const start = zonedToDate(...day, 0, 0, tz);
  const end = zonedToDate(...addDays(day, 1), 0, 0, tz);
  const clip = (s: string, e: string) => {
    const from = new Date(Math.max(new Date(s).getTime(), start.getTime()));
    const to = new Date(Math.min(new Date(e).getTime(), end.getTime()));
    return from < to ? { from, to } : null;
  };
  const pieces: Piece[] = [];
  for (const sh of shifts) {
    const c = clip(sh.starts_at, sh.ends_at);
    if (c) pieces.push({ kind: "shift", shift: sh, ...c });
  }
  for (const g of gaps) {
    const c = clip(g.starts_at, g.ends_at);
    if (c) pieces.push({ kind: "gap", gap: g, ...c });
  }
  pieces.sort((a, b) => a.from.getTime() - b.from.getTime() || (a.kind === "gap" ? 1 : 0) - (b.kind === "gap" ? 1 : 0));
  const hhmm = (d: Date, isEnd: boolean) => (isEnd && d.getTime() === end.getTime() ? "24:00" : fmtTime(d.toISOString(), tz));

  return (
    <div className={`rounded-xl border p-3 ${isToday ? "border-brand" : "border-line"}`}>
      <p className="mb-2 text-sm font-semibold capitalize">
        {fmtDay(zonedToDate(...day, 12, 0, tz), tz)}
        {isToday && <span className="ml-2 rounded-full bg-brand px-2 py-0.5 text-xs text-brand-foreground">Bugün</span>}
      </p>
      {pieces.length === 0 ? (
        <p className="text-sm text-muted">Vardiya yok.</p>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {pieces.map((p) => {
            const time = `${hhmm(p.from, false)} – ${hhmm(p.to, true)}`;
            if (p.kind === "gap") {
              return (
                <li key={`g${p.gap.starts_at}`} className="flex items-center gap-3 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
                  <span className="w-28 shrink-0 font-mono text-xs">{time}</span>
                  <span className="font-medium">Birincil nöbetçi yok</span>
                </li>
              );
            }
            const s = p.shift;
            const primary = s.level === 1;
            const row = (
              <>
                <span className="w-28 shrink-0 font-mono text-xs">{time}</span>
                <span className={`rounded px-1.5 py-0.5 text-xs ${primary ? "bg-brand text-brand-foreground" : "bg-secondary text-background"}`}>
                  {LEVEL_LABEL[s.level]}
                </span>
                <span className="min-w-0 flex-1 truncate font-medium">{s.person.name}</span>
                {!s.person.phone && <span className="text-xs text-danger">telefon yok</span>}
                {s.note && <span className="hidden truncate text-xs text-muted sm:inline">{s.note}</span>}
              </>
            );
            const cls = `flex items-center gap-3 rounded-lg px-3 py-2 text-sm ${primary ? "bg-brand-soft" : "bg-secondary-soft"}`;
            return (
              <li key={`s${s.id}`}>
                {editBase ? (
                  <Link href={`${editBase}/${s.id}`} className={`${cls} hover:ring-2 hover:ring-brand/40`} title="Düzenle">
                    {row}
                  </Link>
                ) : (
                  <div className={cls}>{row}</div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
