"use client";

// Formlar: giriş/kayıt, ekip, üye, vardiya, entegrasyon anahtarı, profil.
// Hepsi Server Action kullanır; sonuç (hata/başarı) useActionState ile gösterilir.

import Link from "next/link";
import { useActionState } from "react";
import * as actions from "@/app/actions";
import type { FormState } from "@/app/actions";
import type { Member, Role, User } from "@/lib/api";
import { ROLE_LABEL } from "@/lib/format";
import { CopyButton, FormMessage } from "./ui";

type Action = (prev: FormState, fd: FormData) => Promise<FormState>;

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span className="font-medium">{label}</span>
      {children}
      {hint && <span className="text-xs text-muted">{hint}</span>}
    </label>
  );
}

// --------------------------------------------------------------------------- giriş / kayıt

export function AuthForm({ mode, next }: { mode: "giris" | "kullanici-olustur"; next?: string }) {
  const isRegister = mode === "kullanici-olustur";
  const [state, run, pending] = useActionState<FormState, FormData>(
    isRegister ? actions.registerAction : actions.loginAction,
    {},
  );
  const v = state.values ?? {};
  const other = isRegister ? "/giris" : "/kullanici-olustur";
  const otherHref = next ? `${other}?sonra=${encodeURIComponent(next)}` : other;
  return (
    <form action={run} className="flex flex-col gap-4">
      {next && <input type="hidden" name="sonra" value={next} />}
      <fieldset className="flex flex-col gap-3" disabled={pending}>
        {isRegister && (
          <Field label="Ad soyad">
            <input name="name" required minLength={2} autoComplete="name" defaultValue={v.name} className="input" />
          </Field>
        )}
        <Field label="E-posta">
          <input name="email" type="email" required autoComplete="email" defaultValue={v.email} className="input" />
        </Field>
        {isRegister && (
          <Field label="Telefon" hint="Nöbetteyken alarmda aranacak numara. Daha sonra profilden de eklenebilir.">
            <input name="phone" type="tel" autoComplete="tel" placeholder="0555 111 22 33" defaultValue={v.phone} className="input" />
          </Field>
        )}
        <Field label="Şifre" hint={isRegister ? "En az 8 karakter." : undefined}>
          <input
            name="password"
            type="password"
            required
            minLength={isRegister ? 8 : 1}
            maxLength={128}
            autoComplete={isRegister ? "new-password" : "current-password"}
            className="input"
          />
        </Field>
        {isRegister && (
          <Field label="Şifre (tekrar)">
            <input name="password2" type="password" required minLength={8} maxLength={128} autoComplete="new-password" className="input" />
          </Field>
        )}
      </fieldset>
      <FormMessage state={state} />
      <button type="submit" className="btn" disabled={pending}>
        {pending ? "Lütfen bekleyin…" : isRegister ? "Kullanıcı oluştur" : "Giriş yap"}
      </button>
      <p className="text-center text-sm">
        <Link href={otherHref} className="text-muted hover:text-brand">
          {isRegister ? "← Girişe dön" : "Kullanıcı oluştur"}
        </Link>
      </p>
    </form>
  );
}

// --------------------------------------------------------------------------- ekip

export function CreateTeamForm() {
  const [state, run, pending] = useActionState<FormState, FormData>(actions.createTeamAction, {});
  const v = state.values ?? {};
  return (
    <form action={run} className="flex flex-col gap-3">
      <fieldset className="grid gap-3 sm:grid-cols-2" disabled={pending}>
        <Field label="Ekip adı">
          <input name="name" required minLength={2} maxLength={100} placeholder="Bilet Operasyon" defaultValue={v.name} className="input" />
        </Field>
        <Field label="Kısa ad (isteğe bağlı)" hint="Adreste görünür. Boş bırakırsanız addan üretilir.">
          <input name="slug" maxLength={60} pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="bilet-ops" defaultValue={v.slug} className="input" />
        </Field>
      </fieldset>
      <FormMessage state={state} />
      <div>
        <button className="btn" disabled={pending}>
          {pending ? "Oluşturuluyor…" : "Ekip oluştur"}
        </button>
      </div>
    </form>
  );
}

const TIMEZONES = ["Europe/Istanbul", "Europe/London", "Europe/Berlin", "Europe/Amsterdam", "UTC", "America/New_York", "Asia/Dubai"];

export function TeamSettingsForm({
  slug,
  name,
  timezone,
  leaderId,
  members,
}: {
  slug: string;
  name: string;
  timezone: string;
  leaderId: number | null;
  members: Member[];
}) {
  const [state, run, pending] = useActionState<FormState, FormData>(actions.updateTeamAction.bind(null, slug), {});
  const zones = TIMEZONES.includes(timezone) ? TIMEZONES : [timezone, ...TIMEZONES];
  return (
    <form action={run} className="flex flex-col gap-3">
      <fieldset className="grid gap-3 sm:grid-cols-2" disabled={pending}>
        <Field label="Ekip adı">
          <input name="name" required minLength={2} maxLength={100} defaultValue={name} className="input" />
        </Field>
        <Field label="Saat dilimi" hint="Vardiya saatleri bu saat dilimine göre girilir ve gösterilir.">
          <select name="timezone" defaultValue={timezone} className="input">
            {zones.map((z) => (
              <option key={z}>{z}</option>
            ))}
          </select>
        </Field>
        <div className="sm:col-span-2">
          <Field
            label="Takım lideri"
            hint="Alarmda birincil ve yedek nöbetçiye ulaşılamazsa takım lideri aranır. Telefon numarası kayıtlı olmalı."
          >
            <select name="leader" defaultValue={leaderId ?? ""} className="input">
              <option value="">Takım lideri yok</option>
              {members.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.name}
                  {m.phone ? "" : " (telefon yok)"}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </fieldset>
      <FormMessage state={state} />
      <div>
        <button className="btn" disabled={pending}>
          Kaydet
        </button>
      </div>
    </form>
  );
}

export function DeleteTeamForm({ slug }: { slug: string }) {
  const [state, run, pending] = useActionState<FormState, FormData>(actions.deleteTeamAction.bind(null, slug), {});
  return (
    <form action={run} className="flex flex-col gap-3">
      <Field label={`Onaylamak için ekibin kısa adını yazın: ${slug}`}>
        <input name="confirm" autoComplete="off" className="input" />
      </Field>
      <FormMessage state={state} />
      <div>
        <button className="btn-danger" disabled={pending}>
          Ekibi kalıcı olarak sil
        </button>
      </div>
    </form>
  );
}

// --------------------------------------------------------------------------- üyeler

export function AddMemberForm({ slug, canGrantAdmin }: { slug: string; canGrantAdmin: boolean }) {
  const [state, run, pending] = useActionState<FormState, FormData>(actions.addMemberAction.bind(null, slug), {});
  return (
    <form action={run} className="flex flex-col gap-3">
      <fieldset className="flex flex-col gap-3 sm:flex-row sm:items-end" disabled={pending}>
        <div className="flex-1">
          <Field label="E-posta" hint="Kişinin Purpleline kullanıcısı olması gerekir.">
            <input name="email" type="email" required defaultValue={state.values?.email} className="input" key={state.ok} />
          </Field>
        </div>
        {canGrantAdmin && (
          <Field label="Rol">
            <select name="role" defaultValue="member" className="input sm:w-36">
              <option value="member">Üye</option>
              <option value="admin">Yönetici</option>
            </select>
          </Field>
        )}
        <button className="btn sm:mb-5" disabled={pending}>
          Ekle
        </button>
      </fieldset>
      <FormMessage state={state} />
    </form>
  );
}

export function RoleSelect({ slug, userId, role }: { slug: string; userId: number; role: Role }) {
  const [state, run, pending] = useActionState<FormState, FormData>(actions.changeRoleAction.bind(null, slug, userId), {});
  return (
    <form action={run} className="flex flex-col items-end gap-1">
      <select
        name="role"
        defaultValue={role}
        disabled={pending}
        onChange={(e) => e.currentTarget.form?.requestSubmit()}
        className="rounded-lg border border-line bg-background px-2 py-1 text-sm"
        aria-label="Rol"
      >
        <option value="member">{ROLE_LABEL.member}</option>
        <option value="admin">{ROLE_LABEL.admin}</option>
      </select>
      {state.error && <span className="text-xs text-danger">{state.error}</span>}
    </form>
  );
}

// --------------------------------------------------------------------------- vardiya

export function ShiftForm({
  slug,
  members,
  timezone,
  shiftId,
  initial,
}: {
  slug: string;
  members: Member[];
  timezone: string;
  shiftId?: number;
  initial?: Record<string, string>;
}) {
  const action: Action = shiftId
    ? actions.updateShiftAction.bind(null, slug, shiftId)
    : actions.createShiftAction.bind(null, slug);
  const [state, run, pending] = useActionState<FormState, FormData>(action, {});
  const v = { ...initial, ...state.values };
  // Başarılı eklemeden sonra form yeni varsayılanlarla yeniden çizilsin
  const formKey = state.ok ? JSON.stringify(state.values) : "form";
  return (
    <form action={run} key={formKey} className="flex flex-col gap-3">
      <fieldset className="grid gap-3 sm:grid-cols-2" disabled={pending}>
        <Field label="Nöbetçi">
          <select name="user_id" required defaultValue={v.user_id ?? ""} className="input">
            <option value="" disabled>
              Seçin…
            </option>
            {members.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name}
                {m.phone ? "" : " (telefon yok)"}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Seviye" hint="Alarmda önce birincil, ulaşılamazsa yedek aranır.">
          <select name="level" defaultValue={v.level ?? "1"} className="input">
            <option value="1">Birincil</option>
            <option value="2">Yedek</option>
          </select>
        </Field>
        <Field label="Başlangıç">
          <input name="starts_at" type="datetime-local" required defaultValue={v.starts_at} className="input" />
        </Field>
        <Field label="Bitiş">
          <input name="ends_at" type="datetime-local" required defaultValue={v.ends_at} className="input" />
        </Field>
        <div className="sm:col-span-2">
          <Field label="Not (isteğe bağlı)">
            <input name="note" maxLength={200} placeholder="ör. Ayşe yerine" defaultValue={v.note} className="input" />
          </Field>
        </div>
      </fieldset>
      <p className="text-xs text-muted">Saatler ekibin saat dilimine göredir: {timezone}.</p>
      <FormMessage state={state} />
      <div>
        <button className="btn" disabled={pending}>
          {pending ? "Kaydediliyor…" : shiftId ? "Değişiklikleri kaydet" : "Vardiya ekle"}
        </button>
      </div>
    </form>
  );
}

// --------------------------------------------------------------------------- entegrasyon anahtarı

export function TokenForm({ slug }: { slug: string }) {
  const [state, run, pending] = useActionState<FormState, FormData>(actions.createTokenAction.bind(null, slug), {});
  return (
    <div className="flex flex-col gap-3">
      <form action={run} className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <div className="flex-1">
          <Field label="Anahtar adı" hint="Nerede kullanacağınızı yazın; sonra hangisini iptal edeceğinizi bilirsiniz.">
            <input name="name" required minLength={2} maxLength={100} placeholder="n8n alarm akışı" className="input" key={state.token} />
          </Field>
        </div>
        <button className="btn sm:mb-5" disabled={pending}>
          Anahtar oluştur
        </button>
        <fieldset className="flex flex-col gap-1.5 text-sm sm:basis-full">
          <legend className="mb-1 font-medium">İzinler (okuma her zaman açık)</legend>
          <label className="flex items-center gap-2">
            <input type="checkbox" name="can_write_alarms" className="size-4 accent-[var(--brand)]" />
            Alarm geçmişi yazabilir <span className="text-xs text-muted">(n8n alarm akışı)</span>
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" name="can_manage_shifts" className="size-4 accent-[var(--brand)]" />
            Nöbet yönetebilir <span className="text-xs text-muted">(MCP: nöbet devretme ve ekleme)</span>
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" name="can_manage_incidents" className="size-4 accent-[var(--brand)]" />
            Arıza yönetebilir <span className="text-xs text-muted">(MCP: arıza açma, kriz hattına çağırma, kişi arama)</span>
          </label>
        </fieldset>
      </form>
      {state.error && <FormMessage state={state} />}
      {state.token && (
        <div className="rounded-xl border-2 border-brand bg-brand-soft p-4">
          <p className="text-sm font-semibold">{state.ok}</p>
          <p className="mt-1 text-sm">
            Bu anahtarı <b>şimdi kopyalayın</b>; bir daha gösterilmeyecek. Kimseyle paylaşmayın.
          </p>
          <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
            <code className="flex-1 break-all rounded-lg bg-background px-3 py-2 font-mono text-xs">{state.token}</code>
            <CopyButton text={state.token} />
          </div>
        </div>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------- profil

export function ProfileForm({ user }: { user: User }) {
  const [state, run, pending] = useActionState<FormState, FormData>(actions.updateProfileAction, {});
  return (
    <form action={run} className="flex flex-col gap-3">
      <fieldset className="grid gap-3 sm:grid-cols-2" disabled={pending}>
        <Field label="Ad soyad">
          <input name="name" required minLength={2} defaultValue={user.name} className="input" />
        </Field>
        <Field label="Telefon" hint="Nöbetteyken alarmda bu numara aranır. Boş bırakırsanız silinir.">
          <input name="phone" type="tel" placeholder="0555 111 22 33" defaultValue={user.phone ?? ""} className="input" />
        </Field>
      </fieldset>
      <FormMessage state={state} />
      <div>
        <button className="btn" disabled={pending}>
          Kaydet
        </button>
      </div>
    </form>
  );
}

export function PasswordForm() {
  const [state, run, pending] = useActionState<FormState, FormData>(actions.changePasswordAction, {});
  return (
    <form action={run} key={state.ok} className="flex flex-col gap-3">
      <fieldset className="grid gap-3 sm:grid-cols-3" disabled={pending}>
        <Field label="Mevcut şifre">
          <input name="current_password" type="password" required autoComplete="current-password" className="input" />
        </Field>
        <Field label="Yeni şifre">
          <input name="new_password" type="password" required minLength={8} autoComplete="new-password" className="input" />
        </Field>
        <Field label="Yeni şifre (tekrar)">
          <input name="new_password2" type="password" required minLength={8} autoComplete="new-password" className="input" />
        </Field>
      </fieldset>
      <FormMessage state={state} />
      <div>
        <button className="btn-ghost" disabled={pending}>
          Şifreyi değiştir
        </button>
      </div>
    </form>
  );
}
