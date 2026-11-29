import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { DeleteTeamForm, TeamSettingsForm } from "@/components/forms";
import { getMembers } from "@/lib/api";
import { loadTeam } from "@/lib/team";

export const metadata: Metadata = { title: "Ekip ayarları" };

export default function SettingsPage({ params }: PageProps<"/ekipler/[slug]/ayarlar">) {
  return (
    <Suspense fallback={<div className="h-72 animate-pulse rounded-2xl bg-card" />}>
      <Settings params={params} />
    </Suspense>
  );
}

async function Settings({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const { token, team, isAdmin } = await loadTeam(slug, `/ekipler/${slug}/ayarlar`);
  if (!isAdmin) notFound();
  const members = await getMembers(token, slug);
  return (
    <div className="flex flex-col gap-6">
      <section className="card">
        <h2 className="mb-4 text-lg font-semibold">Ekip bilgileri</h2>
        <TeamSettingsForm slug={slug} name={team.name} timezone={team.timezone} leaderId={team.leader?.user_id ?? null} members={members} />
      </section>
      {team.my_role === "owner" && (
        <section className="rounded-2xl border border-danger/40 p-5">
          <h2 className="text-lg font-semibold text-danger">Ekibi sil</h2>
          <p className="mb-4 mt-1 text-sm text-muted">
            Tüm vardiyalar, üyelikler ve entegrasyon anahtarları kalıcı olarak silinir. Bu anahtarları kullanan alarm
            akışları nöbetçi bilgisi alamaz.
          </p>
          <DeleteTeamForm slug={slug} />
        </section>
      )}
    </div>
  );
}
