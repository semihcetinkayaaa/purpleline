import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthCard, AuthPageContent } from "@/components/auth-page";

export const metadata: Metadata = { title: "Kayıt ol" };

export default function RegisterPage({ searchParams }: PageProps<"/kayit">) {
  return (
    <AuthCard title="Hesap oluştur" subtitle="Ekibinizi kurun ya da bir ekibe eklenmek için kayıt olun.">
      <Suspense fallback={<div className="h-96 animate-pulse rounded-xl bg-background" />}>
        <AuthPageContent mode="kayit" searchParams={searchParams} />
      </Suspense>
    </AuthCard>
  );
}
