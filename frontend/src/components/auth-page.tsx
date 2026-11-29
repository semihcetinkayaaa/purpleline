import { redirect } from "next/navigation";
import { BRAND } from "@/lib/format";
import { getCurrentUser, safeNext } from "@/lib/session";
import { AuthForm } from "./forms";

/** Giriş / kullanıcı oluşturma ekranının içeriği. Suspense içinde çağrılır (çerez ve adres parametresi okur). */
export async function AuthPageContent({
  mode,
  searchParams,
}: {
  mode: "giris" | "kullanici-olustur";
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

/** Sade, kurumsal giriş kartı: logo + başlık + form. */
export function AuthCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mx-auto flex min-h-[calc(100vh-4rem)] max-w-sm flex-col justify-center px-4 py-12">
      <div className="mb-6 flex flex-col items-center gap-3">
        <span className="flex items-center gap-2 text-2xl font-bold tracking-tight">
          <span aria-hidden className="h-7 w-2 rounded-full bg-brand" />
          {BRAND}
        </span>
        <h1 className="text-sm font-medium uppercase tracking-wider text-muted">{title}</h1>
      </div>
      <div className="card p-6">{children}</div>
    </div>
  );
}
