"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorNote } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { SUBJECT_COLORS, SWATCH } from "@/features/learning/options";
import { useAreas } from "@/features/me/api";
import { errorMessage, type S } from "@/lib/api/client";
import { cn, titleCase } from "@/lib/utils";

import { useProjectMutations, type Project, type ProjectStatus } from "./api";
import { parseStack, PROJECT_STATUSES } from "./options";

type Color = (typeof SUBJECT_COLORS)[number];

export function ProjectFormDialog({
  open,
  onOpenChange,
  project,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  project?: Project;
  onSaved?: (id: string) => void;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={project ? "Edit project" : "New project"}
      className="max-w-xl"
    >
      {open ? (
        <ProjectForm
          project={project}
          onDone={(id) => {
            onOpenChange(false);
            onSaved?.(id);
          }}
        />
      ) : null}
    </Dialog>
  );
}

function ProjectForm({ project, onDone }: { project?: Project; onDone: (id: string) => void }) {
  const [name, setName] = useState(project?.name ?? "");
  const [description, setDescription] = useState(project?.description ?? "");
  const [status, setStatus] = useState<ProjectStatus>(project?.status ?? "active");
  const [repo, setRepo] = useState(project?.repo_url ?? "");
  const [deploy, setDeploy] = useState(project?.deploy_url ?? "");
  const [stack, setStack] = useState(project?.tech_stack.join(", ") ?? "");
  const [objectives, setObjectives] = useState(project?.objectives ?? "");
  const [areaId, setAreaId] = useState(project?.area_id ?? "");
  const [color, setColor] = useState<Color>((project?.color as Color | undefined) ?? "slate");
  const areas = useAreas();
  const { create, update } = useProjectMutations();
  const m = project ? update : create;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body: S["ProjectCreate"] = {
      name: name.trim(),
      description: description.trim() || null,
      status,
      repo_url: repo.trim() || null,
      deploy_url: deploy.trim() || null,
      tech_stack: parseStack(stack),
      objectives: objectives.trim() || null,
      area_id: areaId || null,
      color,
    };
    try {
      const saved = project ? await update.mutateAsync({ id: project.id, ...body }) : await create.mutateAsync(body);
      if (!project) toast.success(`Added ${saved.name}`);
      onDone(saved.id);
    } catch {
      // shown below
    }
  }

  return (
    <form onSubmit={submit} className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      {m.error ? (
        <div className="sm:col-span-2">
          <ErrorNote message={errorMessage(m.error)} />
        </div>
      ) : null}
      <Field id="p-name" label="Name" className="sm:col-span-2">
        <Input id="p-name" autoFocus required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      <Field id="p-desc" label="One-line description" className="sm:col-span-2">
        <Input id="p-desc" maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      <Field id="p-status" label="Status">
        <Select id="p-status" value={status} onChange={(e) => setStatus(e.target.value as ProjectStatus)}>
          {PROJECT_STATUSES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="p-area" label="Area">
        <Select id="p-area" value={areaId} onChange={(e) => setAreaId(e.target.value)}>
          <option value="">No area</option>
          {areas.data
            ?.filter((a) => !a.archived_at || a.id === areaId)
            .map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
        </Select>
      </Field>
      <Field id="p-repo" label="Repository URL">
        <Input
          id="p-repo"
          type="url"
          placeholder="https://github.com/…"
          maxLength={500}
          value={repo}
          onChange={(e) => setRepo(e.target.value)}
        />
      </Field>
      <Field id="p-deploy" label="Deployment URL">
        <Input
          id="p-deploy"
          type="url"
          placeholder="https://…"
          maxLength={500}
          value={deploy}
          onChange={(e) => setDeploy(e.target.value)}
        />
      </Field>
      <Field id="p-stack" label="Tech stack" hint="Comma-separated" className="sm:col-span-2">
        <Input
          id="p-stack"
          placeholder="Next.js, FastAPI, PostgreSQL"
          value={stack}
          onChange={(e) => setStack(e.target.value)}
        />
      </Field>
      <Field id="p-obj" label="Objectives" hint="Markdown" className="sm:col-span-2">
        <Textarea id="p-obj" maxLength={20000} value={objectives} onChange={(e) => setObjectives(e.target.value)} />
      </Field>
      <fieldset className="sm:col-span-2">
        <legend className="mb-1.5 text-xs font-medium text-muted">Colour</legend>
        <div className="flex flex-wrap gap-2">
          {SUBJECT_COLORS.map((c) => (
            <label
              key={c}
              className={cn(
                "flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring/40",
                color === c ? "border-accent bg-accent-soft" : "border-border hover:bg-surface-2",
              )}
            >
              <input
                type="radio"
                name="p-color"
                value={c}
                checked={color === c}
                onChange={() => setColor(c)}
                className="sr-only"
              />
              <span className={cn("size-3 rounded-full", SWATCH[c])} aria-hidden />
              {titleCase(c)}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="flex justify-end sm:col-span-2">
        <Button type="submit" loading={m.isPending}>
          {project ? "Save" : "Create project"}
        </Button>
      </div>
    </form>
  );
}
