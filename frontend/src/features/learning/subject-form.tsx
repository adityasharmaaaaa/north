"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorNote } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { useGoals } from "@/features/goals/api";
import { errorMessage } from "@/lib/api/client";
import { cn, titleCase } from "@/lib/utils";

import { useLearningMutations, type Subject, type SubjectColor } from "./api";
import { SUBJECT_COLORS, SWATCH } from "./options";

export function SubjectFormDialog({
  open,
  onOpenChange,
  subject,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  subject?: Subject;
  onSaved?: (id: string) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={subject ? "Edit subject" : "New subject"}>
      {open ? (
        <SubjectForm
          subject={subject}
          onDone={(id) => {
            onOpenChange(false);
            onSaved?.(id);
          }}
        />
      ) : null}
    </Dialog>
  );
}

function SubjectForm({ subject, onDone }: { subject?: Subject; onDone: (id: string) => void }) {
  const [name, setName] = useState(subject?.name ?? "");
  const [description, setDescription] = useState(subject?.description ?? "");
  const [color, setColor] = useState<SubjectColor>(subject?.color ?? "amber");
  const [goalId, setGoalId] = useState(subject?.goal_id ?? "");
  const goals = useGoals({ status: ["active", "draft", "paused"] });
  const { createSubject, updateSubject } = useLearningMutations();
  const m = subject ? updateSubject : createSubject;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = { name: name.trim(), description: description.trim() || null, color, goal_id: goalId || null };
    try {
      const saved = subject
        ? await updateSubject.mutateAsync({ id: subject.id, ...body })
        : await createSubject.mutateAsync(body);
      if (!subject) toast.success(`Added ${saved.name}`);
      onDone(saved.id);
    } catch {
      // shown below
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {m.error ? <ErrorNote message={errorMessage(m.error)} /> : null}
      <Field id="s-name" label="Name">
        <Input id="s-name" autoFocus required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      <Field id="s-desc" label="What it covers" hint="Optional. GoalPilot reads this when planning for the subject.">
        <Textarea id="s-desc" maxLength={4000} value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      <fieldset>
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
                name="s-color"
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
      <Field
        id="s-goal"
        label="Serves goal"
        hint="Study tasks can count toward this goal; GoalPilot plans can link to the topics."
      >
        <Select id="s-goal" value={goalId} onChange={(e) => setGoalId(e.target.value)}>
          <option value="">No goal</option>
          {goals.data?.map((g) => (
            <option key={g.id} value={g.id}>
              {g.title}
            </option>
          ))}
        </Select>
      </Field>
      <div className="flex justify-end">
        <Button type="submit" loading={m.isPending}>
          {subject ? "Save" : "Create subject"}
        </Button>
      </div>
    </form>
  );
}
