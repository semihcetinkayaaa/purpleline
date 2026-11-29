import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { deleteShiftAction } from "@/app/actions";
import { ShiftForm } from "@/components/forms";
import { ConfirmButton } from "@/components/ui";
import { ApiError, getMembers, getShift } from "@/lib/api";
import { duration, fmtDateTime, toLocalInput } from "@/lib/format";
import { loadTeam } from "@/lib/team";

export const metadata: Metadata = { title: "Vardiyayı düzenle" };

export default function EditShiftPage({ params }: PageProps<"/ekipler/[slug]/vardiya/[id]">) {
  return (
    <Suspense fallback={<div className="h-96 animate-pulse rounded-2xl bg-card" />}>
      <EditShift params={params} />
    </Suspense>
  );
}

async function EditShift({ params }: { params: Promise<{ slug: string; id: string }> }) {
  const { slug, id } = await params;
  const shiftId = Number(id);
  if (!Number.isInteger(shiftId) || shiftId <= 0) notFound();
  const { token, team, isAdmin } = await loadTeam(slug, `/ekipler/${slug}/vardiya/${id}`);
  if (!isAdmin) notFound();
  let shift;
  try {
    shift = await getShift(token, slug, shiftId);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  const members = await getMembers(token, slug);
  const tz = team.timezone;

  return (
    <div className="card flex flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Vardiyayı düzenle</h2>
          <p className="mt-1 text-sm text-muted">
            {shift.person.name} · {fmtDateTime(shift.starts_at, tz)} → {fmtDateTime(shift.ends_at, tz)} (
            {duration(shift.starts_at, shift.ends_at)})
          </p>
        </div>
        <ConfirmButton
          action={deleteShiftAction.bind(null, slug, shift.id)}
          label="Vardiyayı sil"
          confirm={`${shift.person.name} için bu vardiya silinsin mi?`}
        />
      </div>
      <ShiftForm
        slug={slug}
        members={members}
        timezone={tz}
        shiftId={shift.id}
        initial={{
          user_id: String(shift.person.user_id),
          level: String(shift.level),
          starts_at: toLocalInput(shift.starts_at, tz),
          ends_at: toLocalInput(shift.ends_at, tz),
          note: shift.note ?? "",
        }}
      />
      <Link href={`/ekipler/${slug}`} className="text-sm text-muted hover:text-foreground">
        ← Takvime dön
      </Link>
    </div>
  );
}
