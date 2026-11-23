"use client";

import { CalendarSync, RefreshCw, Unplug } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Field, Select } from "@/components/ui/input";
import { errorMessage } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";

import { useGoogleSettings, useIntegrationMutations, useIntegrations, type IntegrationInfo } from "./api";
import { GitHubSettings } from "./github-settings";

const CALLBACK_ERRORS: Record<string, string> = {
  access_denied: "Google access wasn't granted.",
  invalid_state: "That sign-in link expired. Try connecting again.",
  google_no_refresh_token: "Google didn't grant offline access. Remove the app in your Google account and try again.",
  cancelled: "Connecting was cancelled.",
};

/** Settings › Integrations: Google Calendar (two-way) and GitHub (read-only). */
export function IntegrationsSettings({ children }: { children?: ReactNode }) {
  const list = useIntegrations();
  const params = useSearchParams();

  // The OAuth callback lands here with the outcome.
  useEffect(() => {
    if (params.get("integration") !== "google") return;
    if (params.get("status") === "connected") toast.success("Google Calendar connected. Syncing now…");
    const error = params.get("error");
    if (error) toast.error(CALLBACK_ERRORS[error] ?? "Couldn't connect Google Calendar.");
  }, [params]);

  const google = list.data?.find((i) => i.provider === "google");
  const github = list.data?.find((i) => i.provider === "github");
  return (
    <Card id="integrations">
      <CardHeader
        title="Integrations"
        description="Keep your other tools in step. Credentials are encrypted on the server."
      />
      <CardBody className="space-y-6">
        {list.error ? <ErrorNote message={errorMessage(list.error)} /> : null}
        {!list.data ? <Skeleton className="h-24" /> : google ? <GoogleCalendar info={google} /> : null}
        {github ? <GitHubSettings info={github} /> : null}
        {children}
      </CardBody>
    </Card>
  );
}

function GoogleCalendar({ info }: { info: IntegrationInfo }) {
  const { connectGoogle, syncGoogle, disconnect } = useIntegrationMutations();
  const onError = (e: unknown) => toast.error(errorMessage(e));
  return (
    <section aria-labelledby="g-cal" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <CalendarSync className="size-5 text-accent" aria-hidden />
        <h3 id="g-cal" className="text-sm font-medium">
          Google Calendar
        </h3>
        {info.connected ? (
          <Badge tone={info.status === "ok" ? "success" : info.status === "revoked" ? "danger" : "warning"}>
            {info.status === "ok" ? "Connected" : info.status === "revoked" ? "Reconnect needed" : "Sync problem"}
          </Badge>
        ) : null}
        {info.account ? <span className="text-xs text-muted">{info.account}</span> : null}
      </div>
      {!info.connected ? (
        <div className="space-y-2">
          <p className="text-sm text-muted">
            Two-way sync: your Google events appear here and edits flow both ways. Planned work blocks go to a separate
            &ldquo;Command Center&rdquo; calendar so your phone shows your plan.
          </p>
          {info.available ? (
            <Button onClick={() => connectGoogle.mutate(undefined, { onError })} loading={connectGoogle.isPending}>
              Connect Google Calendar
            </Button>
          ) : (
            <p className="text-xs text-muted">
              Not set up on the server: add GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and ENCRYPTION_KEY to backend/.env
              (see docs/operations.md).
            </p>
          )}
        </div>
      ) : (
        <>
          {info.last_error ? <p className="text-xs text-warning">{info.last_error}</p> : null}
          <p className="text-xs text-muted">
            {info.last_sync_at ? `Last synced ${fmtRelative(info.last_sync_at)}.` : "Not synced yet."} Syncs every
            couple of minutes while the worker runs.
          </p>
          <div className="flex flex-wrap gap-2">
            {info.status === "revoked" ? (
              <Button
                size="sm"
                onClick={() => connectGoogle.mutate(undefined, { onError })}
                loading={connectGoogle.isPending}
              >
                Reconnect
              </Button>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                loading={syncGoogle.isPending}
                onClick={() =>
                  syncGoogle.mutate(undefined, {
                    onSuccess: (r) =>
                      r.status === "revoked"
                        ? toast.error("Google refused the connection. Reconnect it.")
                        : toast.success(
                            `Synced: ${r.pulled} in, ${r.pushed} out${r.conflicts ? `, ${r.conflicts} conflicts resolved` : ""}.`,
                          ),
                    onError,
                  })
                }
              >
                <RefreshCw className="size-3.5" /> Sync now
              </Button>
            )}
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                if (
                  confirm("Disconnect Google Calendar? Imported Google events are removed here; your own events stay.")
                )
                  disconnect.mutate("google", { onError });
              }}
            >
              <Unplug className="size-3.5" /> Disconnect
            </Button>
          </div>
          {info.status !== "revoked" ? <GoogleOptions /> : null}
        </>
      )}
    </section>
  );
}

function GoogleOptions() {
  const settings = useGoogleSettings(true);
  const { saveGoogle } = useIntegrationMutations();
  if (settings.error) return <ErrorNote message={errorMessage(settings.error)} />;
  if (!settings.data) return <Skeleton className="h-24" />;
  const s = settings.data;
  const synced = s.calendars.filter((c) => c.synced).map((c) => c.id);
  const save = (body: Parameters<typeof saveGoogle.mutate>[0]) =>
    saveGoogle.mutate(body, { onError: (e) => toast.error(errorMessage(e)) });

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <fieldset className="space-y-1.5">
        <legend className="mb-1 text-xs font-medium text-muted">Calendars synced both ways</legend>
        {s.calendars.map((c) => (
          <label key={c.id} className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={c.synced}
              onChange={(e) => {
                if (!e.target.checked && !confirm(`Stop syncing "${c.summary}"? Its events are removed here.`)) return;
                save({ synced: e.target.checked ? [...synced, c.id] : synced.filter((id) => id !== c.id) });
              }}
            />
            <span className="truncate">{c.summary}</span>
            {c.primary ? <span className="text-[11px] text-muted">primary</span> : null}
          </label>
        ))}
      </fieldset>
      <div className="space-y-3">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={s.push_new} onChange={(e) => save({ push_new: e.target.checked })} />
          Add events I create here to Google
        </label>
        <Field id="g-default" label="New events go to">
          <Select
            id="g-default"
            value={s.default_calendar ?? ""}
            disabled={!s.push_new}
            onChange={(e) => save({ default_calendar: e.target.value || null })}
          >
            {s.calendars
              .filter((c) => c.synced)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {c.summary}
                </option>
              ))}
          </Select>
        </Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={s.work_blocks} onChange={(e) => save({ work_blocks: e.target.checked })} />
          Show planned work blocks in a &ldquo;Command Center&rdquo; Google calendar
        </label>
      </div>
    </div>
  );
}
