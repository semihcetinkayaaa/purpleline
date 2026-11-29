import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import { Suspense } from "react";
import { getCurrentUser } from "@/lib/session";
import { BRAND, initials } from "@/lib/format";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin", "latin-ext"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: `${BRAND} | Nöbet yönetimi`, template: `%s | ${BRAND}` },
  description: "Uygulama yönetim ekipleri için nöbet (on-call) takvimi ve alarm entegrasyonu.",
  robots: { index: false },
};

function Logo() {
  return (
    <span className="flex items-center gap-2 font-bold tracking-tight">
      <span aria-hidden className="h-5 w-1.5 rounded-full bg-brand" />
      {BRAND}
    </span>
  );
}

/** Üst menüdeki kullanıcı alanı (çerez okur, Suspense içinde). */
async function UserMenu() {
  let user = null;
  try {
    user = await getCurrentUser();
  } catch {}
  if (!user) {
    return (
      <Link href="/giris" className="rounded-full bg-brand px-4 py-1.5 text-sm font-medium text-brand-foreground hover:opacity-90">
        Giriş yap
      </Link>
    );
  }
  return (
    <div className="flex items-center gap-2">
      <Link href="/ekipler" className="rounded-full px-3 py-1.5 text-sm text-muted hover:text-foreground">
        Ekiplerim
      </Link>
      <Link href="/profil" className="flex items-center gap-2 rounded-full border border-line py-1 pl-1 pr-3 text-sm hover:border-brand">
        <span className="flex size-7 items-center justify-center rounded-full bg-brand text-xs font-bold text-brand-foreground">
          {initials(user.name)}
        </span>
        <span className="max-w-28 truncate">{user.name.split(" ")[0]}</span>
      </Link>
    </div>
  );
}

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="tr" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <header className="border-b border-line">
          <nav className="mx-auto flex h-16 max-w-5xl items-center gap-4 px-4">
            <Link href="/" className="text-lg">
              <Logo />
            </Link>
            <div className="ml-auto">
              <Suspense fallback={<span className="inline-block h-9 w-28 animate-pulse rounded-full bg-card" />}>
                <UserMenu />
              </Suspense>
            </div>
          </nav>
        </header>
        <main className="flex-1">{children}</main>
        <footer className="border-t border-line py-6 text-center text-xs text-muted">
          {BRAND} · ekipler için nöbet yönetimi
        </footer>
      </body>
    </html>
  );
}
