import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { revokeTokenAction, setTokenPermissionAction } from "@/app/actions";
import { TokenForm } from "@/components/forms";
import { ConfirmButton } from "@/components/ui";
import { getTokens, type ApiToken, type TokenPermission } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { loadTeam } from "@/lib/team";

export const metadata: Metadata = { title: "Entegrasyon" };

const PUBLIC_API = (process.env.PUBLIC_API_URL ?? "https://purpleline-api.semihcetinkaya.tech").replace(/\/$/, "");

const PERMS: { key: TokenPermission; label: string; on: string; off: string }[] = [
  {
    key: "can_write_alarms",
    label: "alarm geçmişi yazar",
    on: "alarm geçmişine kayıt ekleyebilecek (n8n alarm akışı)",
    off: "artık alarm geçmişine yazamayacak",
  },
  {
    key: "can_manage_shifts",
    label: "nöbet yönetir",
    on: "MCP üzerinden nöbet devredebilecek ve yeni vardiya ekleyebilecek",
    off: "artık nöbetleri değiştiremeyecek",
  },
  {
    key: "can_manage_incidents",
    label: "arıza yönetir",
    on: "MCP üzerinden arıza açabilecek, kişileri kriz hattına çağırabilecek ve SERA ile arayabilecek",
    off: "artık arıza yönetemeyecek ve kimseyi aratamayacak",
  },
];

const permsOf = (t: ApiToken) => PERMS.filter((p) => t[p.key]);

export default function IntegrationPage({ params }: PageProps<"/ekipler/[slug]/entegrasyon">) {
  return (
    <Suspense fallback={<div className="h-96 animate-pulse rounded-2xl bg-card" />}>
      <Integration params={params} />
    </Suspense>
  );
}

async function Integration({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const { token, team, isAdmin } = await loadTeam(slug, `/ekipler/${slug}/entegrasyon`);
  if (!isAdmin) notFound();
  const tokens = await getTokens(token, slug);
  const tz = team.timezone;

  return (
    <div className="flex flex-col gap-6">
      <section className="card">
        <h2 className="text-lg font-semibold">Entegrasyon anahtarları</h2>
        <p className="mb-4 mt-1 text-sm text-muted">
          n8n alarm akışı ve sesli agent bu ekibin nöbetçi bilgisini bu anahtarlarla okur. Anahtarlar sadece bu ekibe
          bağlıdır ve varsayılan olarak <b>sadece okuma</b> yapabilir. n8n alarm akışının anahtarına{" "}
          <b>alarm geçmişi yazma</b> izni verin; görüşme sonuçları Alarmlar sekmesine işlenir.
        </p>
        <TokenForm slug={slug} />
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold">Anahtarlar</h2>
        {tokens.length === 0 ? (
          <p className="card text-sm text-muted">Henüz anahtar yok.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {tokens.map((t) => (
              <li key={t.id} className={`flex flex-wrap items-center gap-3 rounded-xl border border-line p-3 ${t.revoked ? "opacity-60" : ""}`}>
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {t.name}{" "}
                    {t.revoked && <span className="rounded-full bg-danger-soft px-2 py-0.5 text-xs text-danger">iptal edildi</span>}
                    {!t.revoked && (
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs ${permsOf(t).length ? "bg-brand-soft text-brand" : "bg-card text-muted"}`}
                      >
                        {permsOf(t).length ? `okur + ${permsOf(t).map((p) => p.label).join(" + ")}` : "sadece okur"}
                      </span>
                    )}
                  </p>
                  <p className="text-xs text-muted">
                    <span className="font-mono">{t.prefix}…</span> · oluşturuldu {fmtDateTime(t.created_at, tz)} ·{" "}
                    {t.last_used_at ? `son kullanım ${fmtDateTime(t.last_used_at, tz)}` : "hiç kullanılmadı"}
                  </p>
                </div>
                {!t.revoked &&
                  PERMS.map((p) => (
                    <ConfirmButton
                      key={p.key}
                      action={setTokenPermissionAction.bind(null, slug, t.id, p.key, !t[p.key])}
                      label={t[p.key] ? `− ${p.label}` : `+ ${p.label}`}
                      confirm={`"${t.name}" anahtarı ${t[p.key] ? p.off : p.on}. Devam edilsin mi?`}
                      className="btn-ghost"
                    />
                  ))}
                {!t.revoked && (
                  <ConfirmButton
                    action={revokeTokenAction.bind(null, slug, t.id)}
                    label="İptal et"
                    confirm={`"${t.name}" anahtarı iptal edilsin mi? Bu anahtarı kullanan sistemler hemen erişimini kaybeder.`}
                  />
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card">
        <h2 className="text-lg font-semibold">Nasıl kullanılır?</h2>
        <p className="mt-1 text-sm text-muted">Anahtarı isteğin başlığında gönderin:</p>
        <pre className="mt-3 overflow-x-auto rounded-lg bg-background p-3 font-mono text-xs">{`GET ${PUBLIC_API}/api/v1/oncall
X-Api-Key: pl_...`}</pre>
        <p className="mt-3 text-sm text-muted">Cevaptaki önemli alanlar:</p>
        <ul className="mt-2 list-disc pl-5 text-sm text-muted">
          <li>
            <code className="font-mono text-foreground">call_phone</code>, <code className="font-mono text-foreground">call_name</code>: şu an
            aranacak kişi (birincil nöbetçi; onun telefonu yoksa yedek)
          </li>
          <li>
            <code className="font-mono text-foreground">primary</code>, <code className="font-mono text-foreground">secondary</code>: şu anki
            vardiyalar
          </li>
          <li>
            <code className="font-mono text-foreground">?at=2026-12-01T03:00:00</code> ile belirli bir anın nöbetçisi
          </li>
          <li>
            <code className="font-mono text-foreground">/api/v1/shifts</code> (vardiyalar) ve{" "}
            <code className="font-mono text-foreground">/api/v1/gaps</code> (boş saatler)
          </li>
        </ul>
      </section>

      <section className="card">
        <h2 className="text-lg font-semibold">Purpleline MCP (yapay zekâ / sesli asistan)</h2>
        <p className="mt-1 text-sm text-muted">
          SERA ya da başka bir MCP istemcisi bu adrese aynı anahtarla bağlanır; nöbet, alarm ve arıza sorularını cevaplar.
          Anahtarın izinleri varsa nöbet devredebilir, arıza açabilir ve kişileri SERA ile arayabilir. Değişiklik yapan
          araçlar önce ne yapılacağını söyler, kullanıcı onaylarsa uygular; her değişiklik &quot;MCP · anahtar adı&quot;
          olarak kayda geçer.
        </p>
        <pre className="mt-3 overflow-x-auto rounded-lg bg-background p-3 font-mono text-xs">{`${PUBLIC_API}/mcp
Authorization: Bearer pl_...`}</pre>
      </section>
    </div>
  );
}
