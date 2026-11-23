"use client";

import { BellRing, Mail, Monitor, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { errorMessage } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";

import { pushSupported, useDevices, usePrefs, usePrefsMutations, type Prefs, type PrefsPatch } from "./api";

const hhmm = (t: string | null | undefined) => (t ? t.slice(0, 5) : "");

/** Settings › Notifications: channels, what each reminder uses, the digest, quiet hours,
 * and the browsers that receive push. */
export function NotificationSettings() {
  const prefs = usePrefs();
  if (prefs.error) return <ErrorNote message={errorMessage(prefs.error)} />;
  if (!prefs.data) return <Skeleton className="h-64" />;
  return <Form prefs={prefs.data} />;
}

function Form({ prefs: p }: { prefs: Prefs }) {
  const { save, test, subscribe } = usePrefsMutations();
  const [email, setEmail] = useState(p.email ?? "");
  const onError = (e: unknown) => toast.error(errorMessage(e));
  const patch = (body: PrefsPatch) => save.mutate(body, { onError });
  const canPush = p.push_available && pushSupported();

  return (
    <Card>
      <CardHeader
        title="Notifications"
        description="Push for what's due now, an email only when it's urgent, and one morning digest."
      />
      <CardBody className="space-y-6">
        <section aria-labelledby="n-channels" className="grid gap-4 sm:grid-cols-2">
          <h3 id="n-channels" className="sr-only">
            Channels
          </h3>
          <div className="space-y-2 rounded-lg border border-border p-3">
            <label className="flex items-center gap-2 text-sm font-medium">
              <input
                type="checkbox"
                checked={p.push_enabled}
                onChange={(e) => patch({ push_enabled: e.target.checked })}
              />
              <BellRing className="size-4 text-muted" aria-hidden /> Browser push
            </label>
            {!p.push_available ? (
              <p className="text-xs text-muted">Not set up on the server: run `make vapid` and add the keys.</p>
            ) : !pushSupported() ? (
              <p className="text-xs text-muted">This browser doesn&apos;t support push.</p>
            ) : (
              <p className="text-xs text-muted">
                {p.devices ? `${p.devices} browser${p.devices > 1 ? "s" : ""} receiving push.` : "No browser yet."}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="secondary"
                disabled={!canPush}
                loading={subscribe.isPending}
                onClick={() =>
                  subscribe.mutate(p.vapid_public_key!, {
                    onSuccess: () => toast.success("This browser will get notifications."),
                    onError,
                  })
                }
              >
                Allow in this browser
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={!p.devices}
                loading={test.isPending && test.variables === "push"}
                onClick={() => test.mutate("push", { onSuccess: (r) => toast.message(r.detail), onError })}
              >
                Send a test
              </Button>
            </div>
          </div>
          <div className="space-y-2 rounded-lg border border-border p-3">
            <label className="flex items-center gap-2 text-sm font-medium">
              <input
                type="checkbox"
                checked={p.email_enabled}
                onChange={(e) => patch({ email_enabled: e.target.checked })}
              />
              <Mail className="size-4 text-muted" aria-hidden /> Email
            </label>
            {!p.email_available ? (
              <p className="text-xs text-muted">Not set up on the server: add SMTP_HOST and friends to backend/.env.</p>
            ) : null}
            <form
              className="flex items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                patch({ email: email.trim() || null });
              }}
            >
              <Field id="n-email" label="Send to">
                <Input id="n-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
              </Field>
              <Button size="sm" type="submit" variant="secondary">
                Save
              </Button>
            </form>
            <Button
              size="sm"
              variant="ghost"
              disabled={!p.email_available}
              loading={test.isPending && test.variables === "email"}
              onClick={() => test.mutate("email", { onSuccess: (r) => toast.message(r.detail), onError })}
            >
              Send a test email
            </Button>
          </div>
        </section>

        <section aria-labelledby="n-timing" className="grid gap-4 sm:grid-cols-3">
          <h3 id="n-timing" className="sr-only">
            Timing
          </h3>
          <div className="space-y-2">
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={p.digest_enabled}
                onChange={(e) => patch({ digest_enabled: e.target.checked })}
              />
              Morning digest email
            </label>
            <Field id="n-digest" label="Digest at">
              <Input
                id="n-digest"
                type="time"
                value={hhmm(p.digest_time)}
                disabled={!p.digest_enabled}
                onChange={(e) => e.target.value && patch({ digest_time: e.target.value })}
              />
            </Field>
          </div>
          <Field id="n-quiet-start" label="Quiet from">
            <Input
              id="n-quiet-start"
              type="time"
              value={hhmm(p.quiet_start)}
              onChange={(e) => patch({ quiet_start: e.target.value || null })}
            />
          </Field>
          <Field id="n-quiet-end" label="Quiet until">
            <Input
              id="n-quiet-end"
              type="time"
              value={hhmm(p.quiet_end)}
              onChange={(e) => patch({ quiet_end: e.target.value || null })}
            />
          </Field>
          <p className="text-xs text-muted sm:col-span-3">
            In quiet hours nothing is pushed or emailed; it waits until they end (up to 12 hours). The bell always shows
            everything.
          </p>
        </section>

        <section aria-labelledby="n-kinds">
          <h3 id="n-kinds" className="mb-2 text-sm font-medium">
            What to send
          </h3>
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-muted">
                <th className="py-1 font-normal">Reminder</th>
                <th className="w-16 py-1 text-center font-normal">Push</th>
                <th className="w-16 py-1 text-center font-normal">Email</th>
              </tr>
            </thead>
            <tbody>
              {p.kinds
                .filter((k) => k.kind !== "digest")
                .map((k) => (
                  <tr key={k.kind} className="border-t border-border">
                    <td className="py-1.5">{k.label}</td>
                    <td className="text-center">
                      <input
                        type="checkbox"
                        aria-label={`${k.label}: push`}
                        checked={k.push}
                        onChange={(e) => patch({ kinds: { [k.kind]: { push: e.target.checked, email: k.email } } })}
                      />
                    </td>
                    <td className="text-center">
                      {k.email_allowed ? (
                        <input
                          type="checkbox"
                          aria-label={`${k.label}: email`}
                          checked={k.email}
                          onChange={(e) => patch({ kinds: { [k.kind]: { push: k.push, email: e.target.checked } } })}
                        />
                      ) : (
                        <span className="text-xs text-muted" title="Email is only for urgent reminders">
                          –
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </section>

        <Devices />
      </CardBody>
    </Card>
  );
}

function Devices() {
  const devices = useDevices();
  const { remove } = usePrefsMutations();
  if (!devices.data?.length) return null;
  return (
    <section aria-labelledby="n-devices">
      <h3 id="n-devices" className="mb-2 text-sm font-medium">
        Browsers
      </h3>
      <ul className="space-y-1 text-sm">
        {devices.data.map((d) => (
          <li key={d.id} className="flex items-center gap-2">
            <Monitor className="size-4 text-muted" aria-hidden />
            <span className="min-w-0 truncate">{d.user_agent ?? "Browser"}</span>
            <span className="ml-auto shrink-0 text-[11px] text-muted">
              {d.last_ok_at ? `last push ${fmtRelative(d.last_ok_at)}` : `added ${fmtRelative(d.created_at)}`}
            </span>
            <Button
              size="icon"
              variant="ghost"
              aria-label="Remove this browser"
              onClick={() => remove.mutate(d.id, { onError: (e) => toast.error(errorMessage(e)) })}
            >
              <Trash2 className="size-4" />
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
