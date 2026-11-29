import { redirect } from "next/navigation";
import { Suspense } from "react";
import { getCurrentUser } from "@/lib/session";

// Kurumsal uygulama: tanıtım sayfası yok. Giriş yapılmışsa ekiplere, yapılmamışsa giriş ekranına.
export default function Home() {
  return (
    <Suspense fallback={null}>
      <Redirector />
    </Suspense>
  );
}

async function Redirector(): Promise<null> {
  let user = null;
  try {
    user = await getCurrentUser();
  } catch {}
  redirect(user ? "/ekipler" : "/giris");
}
