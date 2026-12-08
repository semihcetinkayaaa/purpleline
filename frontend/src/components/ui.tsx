"use client";

// Küçük, tekrar kullanılan istemci bileşenleri.

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useActionState, useState } from "react";
import type { FormState } from "@/app/actions";

export function FormMessage({ state }: { state: FormState }) {
  if (state.error)
    return (
      <p role="alert" className="alert-error">
        {state.error}
      </p>
    );
  if (state.ok)
    return (
      <p role="status" className="alert-ok">
        {state.ok}
      </p>
    );
  return null;
}

/** Onay isteyen tek düğmelik işlem (sil, çıkar, iptal et). Hata olursa düğmenin altında gösterir. */
export function ConfirmButton({
  action,
  label,
  confirm,
  className = "btn-danger",
}: {
  action: () => Promise<FormState>;
  label: string;
  confirm: string;
  className?: string;
}) {
  const [state, run, pending] = useActionState<FormState, FormData>(() => action(), {});
  return (
    <form
      action={run}
      onSubmit={(e) => {
        if (!window.confirm(confirm)) e.preventDefault();
      }}
      className="inline-flex flex-col items-end gap-1"
    >
      <button type="submit" className={className} disabled={pending}>
        {pending ? "…" : label}
      </button>
      {state.error && <span className="max-w-64 text-right text-xs text-danger">{state.error}</span>}
    </form>
  );
}

/** Ekip sayfasındaki sekmeler. */
export function TeamTabs({ slug, isAdmin }: { slug: string; isAdmin: boolean }) {
  const pathname = usePathname();
  const base = `/ekipler/${encodeURIComponent(slug)}`;
  const tabs = [
    { href: base, label: "Nöbet" },
    { href: `${base}/alarmlar`, label: "Alarmlar" },
    { href: `${base}/arizalar`, label: "Arızalar" },
    { href: `${base}/uyeler`, label: "Üyeler" },
    ...(isAdmin
      ? [
          { href: `${base}/entegrasyon`, label: "Entegrasyon" },
          { href: `${base}/ayarlar`, label: "Ayarlar" },
        ]
      : []),
  ];
  return (
    <nav className="-mb-px flex gap-1 overflow-x-auto border-b border-line">
      {tabs.map((t) => {
        const active = t.href === base ? pathname === base || pathname.startsWith(`${base}/vardiya`) : pathname.startsWith(t.href);
        return (
          <Link
            key={t.href}
            href={t.href}
            className={`whitespace-nowrap border-b-2 px-4 py-2.5 text-sm ${
              active ? "border-brand font-semibold text-brand" : "border-transparent text-muted hover:text-foreground"
            }`}
          >
            {t.label}
          </Link>
        );
      })}
    </nav>
  );
}

export function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className="btn-ghost shrink-0"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        } catch {}
      }}
    >
      {copied ? "Kopyalandı ✓" : "Kopyala"}
    </button>
  );
}
