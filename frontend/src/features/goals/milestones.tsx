"use client";

import {
  closestCenter,
  DndContext,
  type DragEndEvent,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { GripVertical, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { ProgressBar } from "@/components/ui/progress";
import { useQuickAdd } from "@/components/shell/quick-add";
import { MILESTONE_STATUSES } from "@/features/shared/options";
import type { S } from "@/lib/api/client";
import { cn, minutesLabel, percent, titleCase } from "@/lib/utils";

import { useGoalMutations } from "./api";

export function Milestones({ goal }: { goal: S["GoalDetail"] }) {
  const { createMilestone, reorderMilestones } = useGoalMutations();
  const [order, setOrder] = useState<{ base: S["MilestoneOut"][]; ids: string[] } | null>(null);
  const [title, setTitle] = useState("");
  const [target, setTarget] = useState("");
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const ids = order && order.base === goal.milestones ? order.ids : goal.milestones.map((m) => m.id);
  const byId = new Map(goal.milestones.map((m) => [m.id, m]));

  function onDragEnd({ active, over }: DragEndEvent) {
    if (!over || active.id === over.id) return;
    const next = arrayMove(ids, ids.indexOf(String(active.id)), ids.indexOf(String(over.id)));
    setOrder({ base: goal.milestones, ids: next });
    reorderMilestones.mutate({ goalId: goal.id, ids: next });
  }

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) return;
    await createMilestone.mutateAsync({ goalId: goal.id, title: title.trim(), target_date: target || null });
    setTitle("");
    setTarget("");
  }

  return (
    <div>
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={ids} strategy={verticalListSortingStrategy}>
          <ol className="space-y-2">
            {ids.map((id, i) => {
              const m = byId.get(id);
              return m ? <MilestoneRow key={id} m={m} index={i} goalId={goal.id} /> : null;
            })}
          </ol>
        </SortableContext>
      </DndContext>
      <form onSubmit={add} className="mt-3 flex flex-wrap gap-2">
        <Input
          aria-label="New milestone"
          placeholder="Add a milestone"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          className="min-w-48 flex-1"
        />
        <Input
          aria-label="Milestone target date"
          type="date"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
          className="w-auto"
        />
        <Button type="submit" variant="secondary" loading={createMilestone.isPending}>
          <Plus className="size-4" /> Add
        </Button>
      </form>
    </div>
  );
}

function MilestoneRow({ m, index, goalId }: { m: S["MilestoneOut"]; index: number; goalId: string }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: m.id });
  const { updateMilestone, removeMilestone } = useGoalMutations();
  const add = useQuickAdd();
  const done = m.status === "completed";
  return (
    <li
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={cn("rounded-md border border-border bg-surface p-3", isDragging && "z-10 shadow-lg")}
    >
      <div className="flex items-center gap-2">
        <button
          className="cursor-grab touch-none text-muted"
          aria-label={`Reorder ${m.title}`}
          {...attributes}
          {...listeners}
        >
          <GripVertical className="size-4" />
        </button>
        <span className="w-5 text-xs text-muted tabular-nums">{index + 1}.</span>
        <span className={cn("flex-1 truncate text-sm font-medium", done && "text-muted line-through")}>{m.title}</span>
        {m.target_date ? <span className="hidden text-xs text-muted sm:inline">{m.target_date}</span> : null}
        <Select
          aria-label={`Status of ${m.title}`}
          className="h-7 w-auto text-xs"
          value={m.status}
          onChange={(e) => updateMilestone.mutate({ id: m.id, status: e.target.value as S["MilestoneStatus"] })}
        >
          {MILESTONE_STATUSES.map((s) => (
            <option key={s} value={s}>
              {titleCase(s)}
            </option>
          ))}
        </Select>
        <Button
          size="sm"
          variant="ghost"
          aria-label={`Add task to ${m.title}`}
          onClick={() => add.task({ goal_id: goalId, milestone_id: m.id })}
        >
          <Plus className="size-3.5" />
        </Button>
        <Button size="sm" variant="ghost" aria-label={`Delete ${m.title}`} onClick={() => removeMilestone.mutate(m.id)}>
          <Trash2 className="size-3.5" />
        </Button>
      </div>
      <div className="mt-2 flex items-center gap-3 pl-11">
        <ProgressBar
          value={m.progress}
          label={`${m.title} progress`}
          tone={done ? "success" : "accent"}
          className="flex-1"
        />
        <span className="text-xs text-muted tabular-nums">{percent(m.progress)}</span>
        <Badge>
          {m.task_count} {m.task_count === 1 ? "task" : "tasks"}
        </Badge>
        {m.planned_minutes || m.actual_minutes ? (
          <span className="hidden text-xs text-muted sm:inline">
            {minutesLabel(m.actual_minutes)} worked · {minutesLabel(m.planned_minutes)} planned
          </span>
        ) : null}
      </div>
    </li>
  );
}
