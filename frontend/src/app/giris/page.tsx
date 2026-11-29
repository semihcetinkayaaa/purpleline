import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthCard, AuthPageContent } from "@/components/auth-page";

export const metadata: Metadata = { title: "Giriş yap" };

export default function LoginPage({ searchParams }: PageProps<"/giris">) {
  return (
    <AuthCard title="Giriş yap" subtitle="Ekiplerinizin nöbet takvimine erişin.">
      <Suspense fallback={<div className="h-64 animate-pulse rounded-xl bg-background" />}>
        <AuthPageContent mode="giris" searchParams={searchParams} />
      </Suspense>
    </AuthCard>
  );
}
