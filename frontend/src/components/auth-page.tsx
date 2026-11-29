import { redirect } from "next/navigation";
import { getCurrentUser, safeNext } from "@/lib/session";
import { AuthForm } from "./forms";

/** Giriş/kayıt sayfasının içeriği. Suspense içinde çağrılır (çerez ve adres parametresi okur). */
export async function AuthPageContent({
  mode,
  searchParams,
}: {
  mode: "giris" | "kayit";
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const raw = typeof sp.sonra === "string" ? sp.sonra : undefined;
  const next = raw ? safeNext(raw) : undefined;
  let user = null;
  try {
    user = await getCurrentUser();
  } catch {}
  if (user) redirect(next ?? "/ekipler");
  return <AuthForm mode={mode} next={next} />;
}

export function AuthCard({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-md px-4 py-14">
      <div className="text-center">
        <h1 className="text-2xl font-bold">{title}</h1>
        <p className="mt-2 text-muted">{subtitle}</p>
      </div>
      <div className="card mt-8 p-6">{children}</div>
    </div>
  );
}
