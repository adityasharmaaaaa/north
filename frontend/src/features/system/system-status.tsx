"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, CircleX, RefreshCw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { api, errorMessage, unwrap, type S } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";

const LEVEL = {
  ok: { icon: CircleCheck, label: "OK", tone: "success", cls: "text-success" },
  warn: { icon: CircleAlert, label: "Needs a look", tone: "warning", cls: "text-warning" },
  fail: { icon: CircleX, label: "Problem", tone: "danger", cls: "text-danger" },
} as const;

/** Settings › System: health checks, background jobs, recent server errors, versions. */
export function SystemStatus() {
  const status = useQuery({
    queryKey: ["system-status"],
    queryFn: () => unwrap(api.GET("/api/v1/system/status")),
    refetchInterval: 60_000,
  });
  const s = status.data;
  return (
    <Card id="system">
      <CardHeader
        title="System"
        description="Is everything running? Checks, background jobs and recent errors."
        action={
          <Button
            size="sm"
            variant="ghost"
            onClick={() => status.refetch()}
            loading={status.isFetching}
            aria-label="Refresh status"
          >
            <RefreshCw className="size-3.5" />
          </Button>
        }
      />
      <CardBody className="space-y-6">
        {status.error ? <ErrorNote message={errorMessage(status.error)} /> : null}
        {!s ? <Skeleton className="h-40" /> : <Body s={s} />}
      </CardBody>
    </Card>
  );
}

function Body({ s }: { s: S["SystemStatus"] }) {
  const overall = LEVEL[s.level];
  return (
    <>
      <div className="flex items-center gap-2">
        <Badge tone={overall.tone}>{overall.label}</Badge>
        <span className="text-xs text-muted">
          {Object.entries(s.versions)
            .map(([k, v]) => `${k} ${v}`)
            .join(" · ")}
        </span>
      </div>
      <ul className="grid gap-2 sm:grid-cols-2" aria-label="Health checks">
        {s.checks.map((c) => {
          const l = LEVEL[c.level];
          const Icon = l.icon;
          return (
            <li key={c.name} className="flex items-start gap-2 text-sm">
              <Icon className={`mt-0.5 size-4 shrink-0 ${l.cls}`} aria-label={l.label} />
              <span>
                <span className="font-medium">{c.name}</span>
                <span className="block text-xs text-muted">{c.detail}</span>
              </span>
            </li>
          );
        })}
      </ul>
      <section aria-labelledby="sys-jobs" className="overflow-x-auto">
        <h3 id="sys-jobs" className="mb-2 text-sm font-medium">
          Background jobs
        </h3>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-muted">
              <th className="py-1 font-normal">Job</th>
              <th className="py-1 font-normal">Every</th>
              <th className="py-1 font-normal">Last run</th>
              <th className="py-1 text-right font-normal">Runs / failures (24 h)</th>
            </tr>
          </thead>
          <tbody>
            {s.jobs.map((j) => (
              <tr key={j.job} className="border-t border-border">
                <td className="py-1.5 font-mono text-xs">{j.job}</td>
                <td className="text-xs text-muted">{j.every}</td>
                <td className="text-xs">
                  {j.last_run_at ? (
                    <span className={j.last_ok ? "" : "text-danger"}>
                      {fmtRelative(j.last_run_at)}
                      {j.last_ok ? "" : " · failed"}
                    </span>
                  ) : (
                    <span className="text-muted">never</span>
                  )}
                </td>
                <td className="text-right text-xs tabular-nums">
                  {j.runs_24h} / <span className={j.failures_24h ? "text-danger" : ""}>{j.failures_24h}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section aria-labelledby="sys-errors">
        <h3 id="sys-errors" className="mb-2 text-sm font-medium">
          Recent server errors
        </h3>
        {s.errors.length ? (
          <ul className="space-y-1.5 text-sm">
            {s.errors.map((e, i) => (
              <li key={i}>
                <span className="font-mono text-xs">
                  {e.method} {e.path}
                </span>{" "}
                <span className="text-xs text-danger">{e.exc_type}</span>
                <span className="block truncate text-xs text-muted" title={e.message}>
                  {fmtRelative(e.at)}
                  {e.request_id ? ` · request ${e.request_id}` : ""} · {e.message}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-muted">None in the last 30 days.</p>
        )}
      </section>
    </>
  );
}
