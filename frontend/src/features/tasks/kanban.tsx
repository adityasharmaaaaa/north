"use client";

import {
  closestCorners,
  DndContext,
  type DragEndEvent,
  KeyboardSensor,
  PointerSensor,
  useDroppable,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { Plus } from "lucide-react";
import { useMemo, useState } from "react";

import { useQuickAdd } from "@/components/shell/quick-add";
import { Skeleton } from "@/components/ui/feedback";
import { BOARD_COLUMNS } from "@/features/shared/options";
import type { S } from "@/lib/api/client";
import { cn, titleCase } from "@/lib/utils";

import { useTaskMutations, useTasks } from "./api";
import { groupByStatus, placeCard, type Columns } from "./board";
import { useCompleteTask } from "./complete";
import { TaskMeta } from "./task-row";

export function KanbanBoard({
  onOpen,
  goalId,
  projectId,
}: {
  onOpen: (id: string) => void;
  goalId?: string;
  projectId?: string;
}) {
  const { data, isLoading } = useTasks({
    status: [...BOARD_COLUMNS],
    top_level: true,
    goal_id: goalId,
    project_id: projectId,
    limit: 500,
  });
  const server = useMemo(() => groupByStatus(data?.items ?? [], BOARD_COLUMNS), [data]);
  const [optimistic, setOptimistic] = useState<{ base: Columns; cols: Columns } | null>(null);
  // Optimistic columns apply only until fresh server data replaces what they were based on.
  const columns = optimistic && optimistic.base === server ? optimistic.cols : server;
  const { move } = useTaskMutations();
  const { complete, dialog } = useCompleteTask();
  const add = useQuickAdd();
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  function onDragEnd({ active, over }: DragEndEvent) {
    if (!over || active.id === over.id) return;
    const placed = placeCard(columns, String(active.id), String(over.id));
    if (!placed) return;
    const card = Object.values(columns)
      .flat()
      .find((t) => t.id === active.id);
    setOptimistic({ base: server, cols: placed.columns });
    const status = placed.status as S["TaskStatus"];
    if (status === "completed" && card?.status !== "completed") {
      void complete(String(active.id), { afterId: placed.afterId, beforeId: placed.beforeId });
    } else {
      move.mutate({ id: String(active.id), status, after_id: placed.afterId, before_id: placed.beforeId });
    }
  }

  if (isLoading) return <Skeleton className="h-96" />;

  return (
    <DndContext sensors={sensors} collisionDetection={closestCorners} onDragEnd={onDragEnd}>
      <div className="flex gap-3 overflow-x-auto pb-4">
        {BOARD_COLUMNS.map((status) => (
          <Column
            key={status}
            status={status}
            tasks={columns[status] ?? []}
            onOpen={onOpen}
            onAdd={() => add.task({ status, goal_id: goalId, project_id: projectId })}
          />
        ))}
      </div>
      {dialog}
    </DndContext>
  );
}

function Column({
  status,
  tasks,
  onOpen,
  onAdd,
}: {
  status: string;
  tasks: S["TaskOut"][];
  onOpen: (id: string) => void;
  onAdd: () => void;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: `col:${status}` });
  return (
    <section aria-label={titleCase(status)} className="flex w-72 shrink-0 flex-col rounded-lg bg-surface-2/60">
      <header className="flex items-center justify-between px-3 py-2">
        <h3 className="text-xs font-semibold tracking-wide text-muted uppercase">
          {titleCase(status)} <span className="ml-1 font-normal">{tasks.length}</span>
        </h3>
        <button
          onClick={onAdd}
          className="rounded p-1 text-muted hover:bg-surface hover:text-text"
          aria-label={`Add task to ${titleCase(status)}`}
        >
          <Plus className="size-3.5" />
        </button>
      </header>
      <SortableContext items={tasks.map((t) => t.id)} strategy={verticalListSortingStrategy}>
        <ul
          ref={setNodeRef}
          className={cn("flex min-h-24 flex-1 flex-col gap-2 px-2 pb-2", isOver && "rounded-md ring-2 ring-accent/40")}
        >
          {tasks.map((t) => (
            <Card key={t.id} task={t} onOpen={onOpen} />
          ))}
        </ul>
      </SortableContext>
    </section>
  );
}

function Card({ task, onOpen }: { task: S["TaskOut"]; onOpen: (id: string) => void }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: task.id });
  return (
    // The drag handle (role="button" from dnd-kit) sits inside the <li>, so the list stays a list.
    <li
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={cn("relative", isDragging && "z-10")}
    >
      <div
        {...attributes}
        {...listeners}
        onClick={() => onOpen(task.id)}
        onKeyDown={(e) => {
          listeners?.onKeyDown?.(e);
          if (e.key === "Enter") onOpen(task.id);
        }}
        className={cn(
          "cursor-grab rounded-md border border-border bg-surface p-3 shadow-xs hover:border-accent/40 active:cursor-grabbing",
          isDragging && "opacity-70 shadow-lg",
        )}
      >
        <p className={cn("mb-1.5 text-sm", task.status === "completed" && "text-muted line-through")}>{task.title}</p>
        <TaskMeta task={task} compact />
      </div>
    </li>
  );
}
