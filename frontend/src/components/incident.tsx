"use client";

// Arıza süreçleri: formlar, işlem düğmeleri ve kriz hattı durumunu canlı tutan yenileyici.

import { useRouter } from "next/navigation";
import { useActionState, useEffect, useState } from "react";
import * as actions from "@/app/actions";
import type { FormState } from "@/app/actions";
import type { IncidentDetail, Member } from "@/lib/api";
import { INCIDENT_SEVERITY } from "@/lib/format";
import { FormMessage } from "./ui";

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span className="font-medium">{label}</span>
      {children}
      {hint && <span className="text-xs text-muted">{hint}</span>}
    </label>
  );
}

/** Kriz hattında hareket varken sayfayı birkaç saniyede bir yeniler (sekme görünürken). */
export function AutoRefresh({ seconds, active }: { seconds: number; active: boolean }) {
  const router = useRouter();
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => {
      if (document.visibilityState === "visible") router.refresh();
    }, seconds * 1000);
    return () => clearInterval(id);
  }, [active, seconds, router]);
  return null;
}

/** Tek tıklık işlem (ara, sessize al, durum değiştir...). İsteğe bağlı onay sorar, hatayı altında gösterir. */
export function ActionButton({
  action,
  label,
  pendingLabel = "…",
  confirm,
  className = "btn-ghost",
}: {
  action: () => Promise<FormState>;
  label: string;
  pendingLabel?: string;
  confirm?: string;
  className?: string;
}) {
  const [state, run, pending] = useActionState<FormState, FormData>(() => action(), {});
  return (
    <form
      action={run}
      onSubmit={(e) => {
        if (confirm && !window.confirm(confirm)) e.preventDefault();
      }}
      className="inline-flex flex-col items-start gap-1"
    >
      <button type="submit" className={className} disabled={pending}>
        {pending ? pendingLabel : label}
      </button>
      {state.error && <span className="max-w-72 text-xs text-danger">{state.error}</span>}
    </form>
  );
}

function SeveritySelect({ defaultValue }: { defaultValue: string }) {
  return (
    <select name="severity" defaultValue={defaultValue} className="input">
      {Object.entries(INCIDENT_SEVERITY).map(([k, v]) => (
        <option key={k} value={k}>
          {v.label} – {v.hint}
        </option>
      ))}
    </select>
  );
}

function CommanderSelect({ members, defaultValue }: { members: Member[]; defaultValue?: number | null }) {
  return (
    <select name="commander" defaultValue={defaultValue ?? ""} className="input">
      <option value="">Ben</option>
      {members.map((m) => (
        <option key={m.user_id} value={m.user_id}>
          {m.name}
        </option>
      ))}
    </select>
  );
}

export function NewIncidentForm({ slug, members }: { slug: string; members: Member[] }) {
  const [state, run, pending] = useActionState<FormState, FormData>(actions.createIncidentAction.bind(null, slug), {});
  const v = state.values ?? {};
  return (
    <form action={run} className="flex flex-col gap-3">
      <fieldset className="grid gap-3 sm:grid-cols-2" disabled={pending}>
        <div className="sm:col-span-2">
          <Field label="Başlık" hint="Ne bozuk? Kısa ve net yazın.">
            <input name="title" required minLength={2} maxLength={200} placeholder="Ödemeler başarısız oluyor" defaultValue={v.title} className="input" />
          </Field>
        </div>
        <Field label="Önem">
          <SeveritySelect defaultValue={v.severity || "sev2"} />
        </Field>
        <Field label="Arıza yöneticisi" hint="Süreci yöneten kişi.">
          <CommanderSelect members={members} defaultValue={v.commander ? Number(v.commander) : null} />
        </Field>
        <div className="sm:col-span-2">
          <Field label="Ne oluyor? (isteğe bağlı)" hint="Etki, ilk bulgular. SERA kriz hattına çağırırken bunu da anlatır.">
            <textarea name="summary" rows={3} maxLength={10000} defaultValue={v.summary} className="input" />
          </Field>
        </div>
      </fieldset>
      <FormMessage state={state} />
      <div>
        <button className="btn" disabled={pending}>
          {pending ? "Açılıyor…" : "Arıza aç"}
        </button>
      </div>
    </form>
  );
}

export function OpenFromAlarm({ slug, alarmId, defaultSeverity }: { slug: string; alarmId: number; defaultSeverity: string }) {
  const [severity, setSeverity] = useState(defaultSeverity);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <select
        value={severity}
        onChange={(e) => setSeverity(e.target.value)}
        className="rounded-lg border border-line bg-background px-2 py-1.5 text-sm"
        aria-label="Önem"
      >
        {Object.entries(INCIDENT_SEVERITY).map(([k, v]) => (
          <option key={k} value={k}>
            {v.label}
          </option>
        ))}
      </select>
      <ActionButton
        action={() => actions.openIncidentFromAlarmAction(slug, alarmId, severity)}
        label="Bu alarmdan arıza aç"
        pendingLabel="Açılıyor…"
        className="btn"
      />
    </div>
  );
}

export function IncidentEditForm({ slug, incident, members }: { slug: string; incident: IncidentDetail; members: Member[] }) {
  const [state, run, pending] = useActionState<FormState, FormData>(
    actions.updateIncidentAction.bind(null, slug, incident.id),
    {},
  );
  return (
    <form action={run} className="flex flex-col gap-3">
      <fieldset className="grid gap-3 sm:grid-cols-2" disabled={pending}>
        <div className="sm:col-span-2">
          <Field label="Başlık">
            <input name="title" required minLength={2} maxLength={200} defaultValue={incident.title} className="input" />
          </Field>
        </div>
        <Field label="Önem">
          <SeveritySelect defaultValue={incident.severity} />
        </Field>
        <Field label="Arıza yöneticisi">
          <select name="commander" defaultValue={incident.commander?.id ?? ""} className="input">
            {members.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name}
              </option>
            ))}
          </select>
        </Field>
        <div className="sm:col-span-2">
          <Field label="Ne oluyor?">
            <textarea name="summary" rows={3} maxLength={10000} defaultValue={incident.summary ?? ""} className="input" />
          </Field>
        </div>
      </fieldset>
      <FormMessage state={state} />
      <div>
        <button className="btn-ghost" disabled={pending}>
          Kaydet
        </button>
      </div>
    </form>
  );
}

export function AddParticipantForm({ slug, incidentId, candidates }: { slug: string; incidentId: number; candidates: Member[] }) {
  const [state, run, pending] = useActionState<FormState, FormData>(
    actions.addParticipantAction.bind(null, slug, incidentId),
    {},
  );
  if (candidates.length === 0) return <p className="text-sm text-muted">Ekibin tüm üyeleri listede.</p>;
  return (
    <form action={run} key={state.ok} className="flex flex-col gap-2">
      <fieldset className="flex flex-col gap-2 sm:flex-row sm:items-end" disabled={pending}>
        <div className="flex-1">
          <Field label="Kişi">
            <select name="user_id" required defaultValue="" className="input">
              <option value="" disabled>
                Seçin…
              </option>
              {candidates.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.name}
                  {m.phone ? "" : " (telefon yok)"}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <div className="flex-1">
          <Field label="Rolü (isteğe bağlı)">
            <input name="role" maxLength={60} placeholder="ör. Veritabanı uzmanı" className="input" />
          </Field>
        </div>
        <button className="btn-ghost" disabled={pending}>
          Ekle
        </button>
      </fieldset>
      {state.error && <FormMessage state={state} />}
    </form>
  );
}

export function NoteForm({ slug, incidentId }: { slug: string; incidentId: number }) {
  const [state, run, pending] = useActionState<FormState, FormData>(
    actions.addIncidentNoteAction.bind(null, slug, incidentId),
    {},
  );
  return (
    <form action={run} key={state.ok} className="flex flex-col gap-2">
      <div className="flex gap-2">
        <input
          name="text"
          required
          maxLength={2000}
          placeholder="Zaman çizelgesine not: bulgu, karar, yapılan işlem…"
          defaultValue={state.values?.text}
          className="input"
          disabled={pending}
        />
        <button className="btn-ghost shrink-0" disabled={pending}>
          Ekle
        </button>
      </div>
      {state.error && <FormMessage state={state} />}
    </form>
  );
}

export function ReportForm({ slug, incident }: { slug: string; incident: IncidentDetail }) {
  const [state, run, pending] = useActionState<FormState, FormData>(
    actions.updateIncidentAction.bind(null, slug, incident.id),
    {},
  );
  return (
    <form action={run} className="flex flex-col gap-3">
      <fieldset className="flex flex-col gap-3" disabled={pending}>
        <Field label="Kök neden" hint="Arızaya asıl ne yol açtı?">
          <textarea name="root_cause" rows={3} maxLength={10000} defaultValue={incident.root_cause ?? ""} className="input" />
        </Field>
        <Field label="Çözüm" hint="Hizmet nasıl normale döndü?">
          <textarea name="resolution" rows={3} maxLength={10000} defaultValue={incident.resolution ?? ""} className="input" />
        </Field>
        <Field label="Kalıcı önlemler" hint="Tekrar olmaması için yapılacaklar.">
          <textarea name="follow_ups" rows={3} maxLength={10000} defaultValue={incident.follow_ups ?? ""} className="input" />
        </Field>
      </fieldset>
      <FormMessage state={state} />
      <div>
        <button className="btn-ghost" disabled={pending}>
          Raporu kaydet
        </button>
      </div>
    </form>
  );
}

export function LinkToIncidentForm({
  slug,
  alarmId,
  incidents,
}: {
  slug: string;
  alarmId: number;
  incidents: { id: number; title: string }[];
}) {
  const [state, run, pending] = useActionState<FormState, FormData>(
    actions.linkAlarmToIncidentAction.bind(null, slug, alarmId),
    {},
  );
  if (incidents.length === 0) return null;
  return (
    <form action={run} className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <select name="incident" required defaultValue="" className="rounded-lg border border-line bg-background px-2 py-1.5 text-sm" aria-label="Arıza">
          <option value="" disabled>
            Süren bir arızaya bağla…
          </option>
          {incidents.map((i) => (
            <option key={i.id} value={i.id}>
              #{i.id} {i.title}
            </option>
          ))}
        </select>
        <button className="btn-ghost" disabled={pending}>
          {pending ? "…" : "Bağla"}
        </button>
      </div>
      {state.error && <span className="text-xs text-danger">{state.error}</span>}
    </form>
  );
}
