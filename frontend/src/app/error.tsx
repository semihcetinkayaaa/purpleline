"use client";

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div className="mx-auto max-w-md px-4 py-20 text-center">
      <h1 className="text-xl font-semibold">Bir sorun oluştu</h1>
      <p className="mt-2 text-muted">
        {error.message.includes("ulaşılamıyor") ? error.message : "Sayfa yüklenemedi. Lütfen biraz sonra tekrar deneyin."}
      </p>
      <button onClick={reset} className="btn mt-6">
        Tekrar dene
      </button>
    </div>
  );
}
