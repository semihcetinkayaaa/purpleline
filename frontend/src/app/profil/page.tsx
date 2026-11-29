import type { Metadata } from "next";
import { Suspense } from "react";
import { logoutAction } from "@/app/actions";
import { PasswordForm, ProfileForm } from "@/components/forms";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Profilim" };

export default function ProfilePage() {
  return (
    <div className="mx-auto max-w-3xl px-4 py-10">
      <Suspense fallback={<div className="h-96 animate-pulse rounded-2xl bg-card" />}>
        <Profile />
      </Suspense>
    </div>
  );
}

async function Profile() {
  const { user } = await requireUser("/profil");
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Profilim</h1>
          <p className="text-sm text-muted">{user.email}</p>
        </div>
        <form action={logoutAction}>
          <button className="btn-danger">Çıkış yap</button>
        </form>
      </div>
      <section className="card">
        <h2 className="mb-4 text-lg font-semibold">Bilgilerim</h2>
        <ProfileForm user={user} />
      </section>
      <section className="card">
        <h2 className="mb-4 text-lg font-semibold">Şifre değiştir</h2>
        <PasswordForm />
      </section>
    </div>
  );
}
