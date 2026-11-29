import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthCard, AuthPageContent } from "@/components/auth-page";

export const metadata: Metadata = { title: "Kullanıcı oluştur" };

export default function CreateUserPage({ searchParams }: PageProps<"/kullanici-olustur">) {
  return (
    <AuthCard title="Kullanıcı oluştur">
      <Suspense fallback={<div className="h-96 animate-pulse rounded-xl bg-background" />}>
        <AuthPageContent mode="kullanici-olustur" searchParams={searchParams} />
      </Suspense>
    </AuthCard>
  );
}
