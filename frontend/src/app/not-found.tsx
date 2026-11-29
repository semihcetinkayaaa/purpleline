import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-md px-4 py-20 text-center">
      <p className="text-5xl font-bold text-brand">404</p>
      <h1 className="mt-4 text-xl font-semibold">Sayfa bulunamadı</h1>
      <p className="mt-2 text-muted">Aradığınız sayfa yok ya da bu ekibe erişiminiz yok.</p>
      <Link href="/ekipler" className="btn mt-6">
        Ekiplerime dön
      </Link>
    </div>
  );
}
