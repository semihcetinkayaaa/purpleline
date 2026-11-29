import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import { Suspense } from "react";
import { BRAND, initials } from "@/lib/format";
import { getCurrentUser } from "@/lib/session";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin", "latin-ext"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: BRAND, template: `%s | ${BRAND}` },
  description: "Nöbet yönetimi",
  robots: { index: false, follow: false },
};

/** Üst menü: sadece giriş yapılmışken görünür (giriş ekranı kendi logosunu gösterir). Çerez okur, Suspense içinde. */
async function AppHeader() {
  let user = null;
  try {
    user = await getCurrentUser();
  } catch {}
  if (!user) return null;
  return (
    <header className="border-b border-line">
      <nav className="mx-auto flex h-16 max-w-5xl items-center gap-4 px-4">
        <Link href="/ekipler" className="flex items-center gap-2 text-lg font-bold tracking-tight">
          <span aria-hidden className="h-5 w-1.5 rounded-full bg-brand" />
          {BRAND}
        </Link>
        <div className="ml-auto flex items-center gap-2">
          <Link href="/ekipler" className="rounded-full px-3 py-1.5 text-sm text-muted hover:text-foreground">
            Ekipler
          </Link>
          <Link href="/profil" className="flex items-center gap-2 rounded-full border border-line py-1 pl-1 pr-3 text-sm hover:border-brand">
            <span className="flex size-7 items-center justify-center rounded-full bg-brand text-xs font-bold text-brand-foreground">
              {initials(user.name)}
            </span>
            <span className="max-w-28 truncate">{user.name.split(" ")[0]}</span>
          </Link>
        </div>
      </nav>
    </header>
  );
}

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="tr" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <Suspense fallback={<div className="h-16 border-b border-line" />}>
          <AppHeader />
        </Suspense>
        <main className="flex-1">{children}</main>
      </body>
    </html>
  );
}
