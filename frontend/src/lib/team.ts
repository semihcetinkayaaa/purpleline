// Ekip sayfalarında ortak veri yükleme: oturum + ekip (yoksa 404).

import { notFound } from "next/navigation";
import { ApiError, getTeam, type Team } from "./api";
import { requireUser } from "./session";
import type { User } from "./api";

export async function loadTeam(slug: string, returnTo: string): Promise<{ user: User; token: string; team: Team; isAdmin: boolean }> {
  const { user, token } = await requireUser(returnTo);
  try {
    const team = await getTeam(token, slug);
    return { user, token, team, isAdmin: team.my_role !== "member" };
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
}
