"use client";

import { GitBranch, Lock, RefreshCw, Unplug } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { ProjectSelect } from "@/features/projects/project-select";
import { errorMessage } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";

import { useGitHubMutations, useGitHubRepos, useIntegrationMutations, type IntegrationInfo } from "./api";

const TOKEN_URL = "https://github.com/settings/personal-access-tokens/new?description=Command%20Center%20(read-only)";

/** GitHub in Settings › Integrations: a read-only token, and which repos belong to which
 * project. */
export function GitHubSettings({ info }: { info: IntegrationInfo }) {
  const { connect, sync } = useGitHubMutations();
  const { disconnect } = useIntegrationMutations();
  const [token, setToken] = useState("");
  const onError = (e: unknown) => toast.error(errorMessage(e));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    connect.mutate(token.trim(), {
      onSuccess: (r) => {
        setToken("");
        toast.success(`Connected as ${r.account}.`);
      },
      onError,
    });
  };

  return (
    <section aria-labelledby="gh" className="space-y-3 border-t border-border pt-6">
      <div className="flex flex-wrap items-center gap-2">
        <GitBranch className="size-5 text-accent" aria-hidden />
        <h3 id="gh" className="text-sm font-medium">
          GitHub
        </h3>
        {info.connected ? (
          <Badge tone={info.status === "ok" ? "success" : info.status === "revoked" ? "danger" : "warning"}>
            {info.status === "ok" ? "Connected" : info.status === "revoked" ? "New token needed" : "Sync problem"}
          </Badge>
        ) : null}
        {info.account ? <span className="text-xs text-muted">@{info.account}</span> : null}
      </div>
      {!info.available ? (
        <p className="text-xs text-muted">Not set up on the server: add ENCRYPTION_KEY to backend/.env.</p>
      ) : !info.connected || info.status === "revoked" ? (
        <form onSubmit={submit} className="space-y-2">
          <p className="text-sm text-muted">
            Read-only: your commits, pull requests and assigned issues show on their project, and an issue can become a
            task that completes when the issue closes. Nothing is ever written to GitHub.{" "}
            <a href={TOKEN_URL} target="_blank" rel="noreferrer" className="text-accent hover:underline">
              Create a fine-grained token
            </a>{" "}
            with read access to Contents, Issues, Pull requests and Metadata.
          </p>
          <div className="flex items-end gap-2">
            <Field id="gh-token" label="Personal access token">
              <Input
                id="gh-token"
                type="password"
                autoComplete="off"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder="github_pat_…"
              />
            </Field>
            <Button type="submit" loading={connect.isPending} disabled={token.trim().length < 20}>
              Connect
            </Button>
          </div>
        </form>
      ) : (
        <>
          {info.last_error ? <p className="text-xs text-warning">{info.last_error}</p> : null}
          <p className="text-xs text-muted">
            {info.last_sync_at ? `Last synced ${fmtRelative(info.last_sync_at)}.` : "Not synced yet."} Polls hourly
            while the worker runs.
          </p>
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="secondary"
              loading={sync.isPending}
              onClick={() =>
                sync.mutate(undefined, {
                  onSuccess: (r) =>
                    toast.success(`Synced ${r.repos} repo${r.repos === 1 ? "" : "s"}: ${r.new_items} new.`),
                  onError,
                })
              }
            >
              <RefreshCw className="size-3.5" /> Sync now
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() =>
                confirm("Disconnect GitHub? Linked repos are forgotten; tasks you made stay.") &&
                disconnect.mutate("github", { onError })
              }
            >
              <Unplug className="size-3.5" /> Disconnect
            </Button>
          </div>
          <Repos />
        </>
      )}
    </section>
  );
}

function Repos() {
  const repos = useGitHubRepos(true);
  const { link, relink, unlink } = useGitHubMutations();
  const onError = (e: unknown) => toast.error(errorMessage(e));
  if (repos.error) return <ErrorNote message={errorMessage(repos.error)} />;
  if (!repos.data) return <Skeleton className="h-24" />;
  return (
    <ul className="divide-y divide-border rounded-lg border border-border" aria-label="Repositories">
      {repos.data.slice(0, 30).map((r) => (
        <li key={r.full_name} className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
          {r.private ? <Lock className="size-3.5 text-muted" aria-label="Private" /> : null}
          <a href={r.html_url} target="_blank" rel="noreferrer" className="min-w-0 truncate hover:text-accent">
            {r.full_name}
          </a>
          <div className="ml-auto flex items-center gap-2">
            {r.link_id ? (
              <>
                <div className="w-44">
                  <label className="sr-only" htmlFor={`gh-p-${r.full_name}`}>
                    Project for {r.full_name}
                  </label>
                  <ProjectSelect
                    id={`gh-p-${r.full_name}`}
                    value={r.project_id ?? ""}
                    onChange={(v) => relink.mutate({ id: r.link_id!, project_id: v || null }, { onError })}
                  />
                </div>
                <Button size="sm" variant="ghost" onClick={() => unlink.mutate(r.link_id!, { onError })}>
                  Unlink
                </Button>
              </>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => link.mutate({ full_name: r.full_name }, { onError })}
              >
                Link
              </Button>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}
