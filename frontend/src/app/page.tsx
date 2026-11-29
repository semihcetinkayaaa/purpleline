import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { getCurrentUser } from "@/lib/session";

export default function Home() {
  return (
    <Suspense fallback={<div className="mx-auto mt-16 h-72 max-w-3xl animate-pulse rounded-2xl bg-card" />}>
      <HomeContent />
    </Suspense>
  );
}

async function HomeContent() {
  let user = null;
  try {
    user = await getCurrentUser();
  } catch {}
  if (user) redirect("/ekipler");

  const features = [
    { title: "Nöbet takvimi", text: "Vardiyaları başlangıç ve bitiş saatiyle girin; birincil ve yedek nöbetçi ayrı tutulur, çakışmalar engellenir." },
    { title: "Boşluk uyarısı", text: "Nöbetçisi olmayan saatler takvimde kırmızıyla görünür; kimse sahipsiz kalmaz." },
    { title: "Alarm entegrasyonu", text: "n8n ve sesli agent, ekibe özel anahtarla 'şu an kimi aramalıyım?' sorusunun cevabını alır." },
  ];
  return (
    <div className="mx-auto max-w-5xl px-4 py-16">
      <div className="max-w-2xl">
        <p className="text-sm font-semibold uppercase tracking-wider text-brand">Nöbet yönetimi</p>
        <h1 className="mt-3 text-4xl font-bold leading-tight sm:text-5xl">Alarm çaldığında kimin aranacağı hep belli olsun.</h1>
        <p className="mt-4 text-lg text-muted">
          Purpleline, uygulama yönetim ekiplerinin nöbet takvimini tutar ve alarm sistemlerine o anki nöbetçiyi söyler.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link href="/kayit" className="btn">
            Ücretsiz hesap oluştur
          </Link>
          <Link href="/giris" className="btn-ghost">
            Giriş yap
          </Link>
        </div>
      </div>
      <div className="mt-16 grid gap-4 sm:grid-cols-3">
        {features.map((f) => (
          <div key={f.title} className="card">
            <h2 className="font-semibold">{f.title}</h2>
            <p className="mt-2 text-sm text-muted">{f.text}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
