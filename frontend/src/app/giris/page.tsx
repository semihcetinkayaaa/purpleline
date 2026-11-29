import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthCard, AuthPageContent } from "@/components/auth-page";

export const metadata: Metadata = { title: "Giriş" };

export default function LoginPage({ searchParams }: PageProps<"/giris">) {
  return (
    <AuthCard title="Giriş">
      <Suspense fallback={<div className="h-56 animate-pulse rounded-xl bg-background" />}>
        <AuthPageContent mode="giris" searchParams={searchParams} />
      </Suspense>
    </AuthCard>
  );
}
