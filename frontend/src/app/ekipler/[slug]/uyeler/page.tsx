import type { Metadata } from "next";
import { Suspense } from "react";
import { removeMemberAction } from "@/app/actions";
import { AddMemberForm, RoleSelect } from "@/components/forms";
import { ConfirmButton } from "@/components/ui";
import { getMembers } from "@/lib/api";
import { ROLE_LABEL, formatPhone, initials } from "@/lib/format";
import { loadTeam } from "@/lib/team";

export const metadata: Metadata = { title: "Üyeler" };

export default function MembersPage({ params }: PageProps<"/ekipler/[slug]/uyeler">) {
  return (
    <Suspense fallback={<div className="h-96 animate-pulse rounded-2xl bg-card" />}>
      <Members params={params} />
    </Suspense>
  );
}

async function Members({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const { user, token, team, isAdmin } = await loadTeam(slug, `/ekipler/${slug}/uyeler`);
  const members = await getMembers(token, slug);
  const isOwner = team.my_role === "owner";

  return (
    <div className="flex flex-col gap-6">
      {isAdmin && (
        <section className="card">
          <h2 className="text-lg font-semibold">Üye ekle</h2>
          <p className="mb-4 mt-1 text-sm text-muted">
            Eklenen kişi bu ekibi, nöbet takvimini ve üyelerin telefon numaralarını görebilir.
          </p>
          <AddMemberForm slug={slug} canGrantAdmin={isOwner} />
        </section>
      )}

      <section>
        <h2 className="mb-3 text-lg font-semibold">Üyeler ({members.length})</h2>
        <ul className="flex flex-col gap-2">
          {members.map((m) => {
            const self = m.user_id === user.id;
            const canRemove =
              m.role !== "owner" && (self || (isAdmin && (m.role === "member" || isOwner)));
            return (
              <li key={m.user_id} className="flex flex-wrap items-center gap-3 rounded-xl border border-line p-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-brand-soft text-sm font-bold text-brand">
                  {initials(m.name)}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">
                    {m.name} {self && <span className="text-xs text-muted">(siz)</span>}{" "}
                    {team.leader?.user_id === m.user_id && (
                      <span className="rounded-full bg-brand-soft px-2 py-0.5 text-xs text-brand">Takım lideri</span>
                    )}
                  </p>
                  <p className="truncate text-sm text-muted">
                    {m.email} ·{" "}
                    {m.phone ? (
                      <a href={`tel:${m.phone}`} className="font-mono underline">
                        {formatPhone(m.phone)}
                      </a>
                    ) : (
                      <span className="text-danger">telefon yok</span>
                    )}
                  </p>
                </div>
                {isOwner && m.role !== "owner" ? (
                  <RoleSelect slug={slug} userId={m.user_id} role={m.role} />
                ) : (
                  <span className="rounded-full bg-card px-2.5 py-1 text-xs">{ROLE_LABEL[m.role]}</span>
                )}
                {canRemove && (
                  <ConfirmButton
                    action={removeMemberAction.bind(null, slug, m.user_id, self)}
                    label={self ? "Ekipten ayrıl" : "Çıkar"}
                    confirm={self ? `${team.name} ekibinden ayrılmak istiyor musunuz?` : `${m.name} ekipten çıkarılsın mı?`}
                  />
                )}
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
