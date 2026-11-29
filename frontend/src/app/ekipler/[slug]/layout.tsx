import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { TeamTabs } from "@/components/ui";
import { ApiError, getTeam } from "@/lib/api";
import { ROLE_LABEL } from "@/lib/format";
import { requireUser } from "@/lib/session";

export default function TeamLayout({ children, params }: LayoutProps<"/ekipler/[slug]">) {
  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      <Suspense fallback={<div className="mb-6 h-24 animate-pulse rounded-2xl bg-card" />}>
        <TeamHeader params={params} />
      </Suspense>
      {children}
    </div>
  );
}

async function TeamHeader({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const { token } = await requireUser(`/ekipler/${slug}`);
  let team;
  try {
    team = await getTeam(token, slug);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  return (
    <div className="mb-6">
      <Link href="/ekipler" className="text-sm text-muted hover:text-foreground">
        ← Ekipler
      </Link>
      <div className="mb-4 mt-2 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold">{team.name}</h1>
          <p className="text-sm text-muted">
            {team.member_count} üye · takım lideri: {team.leader ? team.leader.name : "atanmamış"} · rolünüz:{" "}
            {ROLE_LABEL[team.my_role]} · {team.timezone}
          </p>
        </div>
      </div>
      <TeamTabs slug={team.slug} isAdmin={team.my_role !== "member"} />
    </div>
  );
}
