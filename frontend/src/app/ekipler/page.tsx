import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { CreateTeamForm } from "@/components/forms";
import { getOnCall, getTeams, type OnCall, type Team } from "@/lib/api";
import { ROLE_LABEL, fmtTime } from "@/lib/format";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Ekiplerim" };

export default function TeamsPage() {
  return (
    <div className="mx-auto max-w-5xl px-4 py-10">
      <Suspense fallback={<div className="h-96 animate-pulse rounded-2xl bg-card" />}>
        <TeamsContent />
      </Suspense>
    </div>
  );
}

async function TeamsContent() {
  const { user, token } = await requireUser("/ekipler");
  const teams = await getTeams(token);
  // Her ekip için şu anki nöbetçi (paralel)
  const onCalls = await Promise.all(teams.map((t) => getOnCall(token, t.slug).catch(() => null)));

  return (
    <div className="flex flex-col gap-10">
      <div>
        <h1 className="text-2xl font-bold">Ekiplerim</h1>
        <p className="mt-1 text-muted">Merhaba {user.name.split(" ")[0]}, üyesi olduğunuz ekipler ve şu anki nöbetçileri.</p>
      </div>

      {!user.phone && (
        <p className="rounded-lg bg-warn-soft px-4 py-3 text-sm text-warn">
          Profilinizde telefon numarası yok; nöbetteyken alarm sizi arayamaz.{" "}
          <Link href="/profil" className="font-semibold underline">
            Telefon ekleyin
          </Link>
        </p>
      )}

      {teams.length === 0 ? (
        <div className="card text-center text-muted">
          Henüz bir ekibe üye değilsiniz. Aşağıdan yeni bir ekip kurabilir ya da ekip yöneticinizden sizi{" "}
          <b className="text-foreground">{user.email}</b> adresiyle eklemesini isteyebilirsiniz.
        </div>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2">
          {teams.map((t, i) => (
            <li key={t.id}>
              <TeamCard team={t} onCall={onCalls[i]} />
            </li>
          ))}
        </ul>
      )}

      <section className="card">
        <h2 className="text-lg font-semibold">Yeni ekip kur</h2>
        <p className="mb-4 mt-1 text-sm text-muted">Ekibi kuran kişi ekibin kurucusu olur ve üyeleri o ekler.</p>
        <CreateTeamForm />
      </section>
    </div>
  );
}

function TeamCard({ team, onCall }: { team: Team; onCall: OnCall | null }) {
  const p = onCall?.primary;
  return (
    <Link href={`/ekipler/${team.slug}`} className="card flex h-full flex-col gap-4 transition hover:border-brand">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="truncate text-lg font-semibold">{team.name}</h2>
          <p className="text-xs text-muted">
            {team.member_count} üye · {ROLE_LABEL[team.my_role]}
          </p>
        </div>
        <span className="rounded-full bg-brand-soft px-2 py-0.5 font-mono text-xs text-brand">{team.slug}</span>
      </div>
      <div className="mt-auto rounded-xl bg-background p-3">
        <p className="text-xs uppercase tracking-wide text-muted">Şu an nöbetçi</p>
        {p ? (
          <p className="mt-1 font-medium">
            {p.person.name} <span className="text-sm font-normal text-muted">· bitiş {fmtTime(p.ends_at, team.timezone)}</span>
          </p>
        ) : (
          <p className="mt-1 font-medium text-danger">Nöbetçi yok</p>
        )}
      </div>
    </Link>
  );
}
