"use client";

import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import {
  ArrowDown,
  ArrowUp,
  Check,
  ChevronRight,
  Circle,
  CircleDot,
  GripVertical,
  IndentDecrease,
  IndentIncrease,
  ListPlus,
  Lock,
  MoreHorizontal,
  NotebookPen,
  Play,
  Plus,
  SquareCheckBig,
  Trash2,
  X,
} from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { errorMessage } from "@/lib/api/client";
import { cn, minutesLabel } from "@/lib/utils";

import { useLearningMutations, type SubjectDetail, type Topic, type TopicStatus } from "./api";
import { CONFIDENCE_LABEL, STATUS_LABEL } from "./options";
import { useStudyActions } from "./study";
import { buildTree, indentMove, outdentMove, reorderMove, stepMove, visibleNodes, type TopicMoveBody } from "./tree";

const NEXT_STATUS: Record<TopicStatus, TopicStatus> = {
  not_started: "learning",
  learning: "completed",
  completed: "not_started",
};

export function TopicTree({ subject, onOpen }: { subject: SubjectDetail; onOpen: (id: string) => void }) {
  const topics = subject.topic_list;
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [addUnder, setAddUnder] = useState<Topic | null>(null);
  const tree = useMemo(() => buildTree(topics), [topics]);
  const rows = useMemo(() => visibleNodes(tree, collapsed), [tree, collapsed]);
  const childCount = useMemo(() => {
    const m = new Map<string, number>();
    for (const t of topics) if (t.parent_topic_id) m.set(t.parent_topic_id, (m.get(t.parent_topic_id) ?? 0) + 1);
    return m;
  }, [topics]);
  const { moveTopic } = useLearningMutations();

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const move = (id: string, body: TopicMoveBody | null) => {
    if (!body) return;
    moveTopic.mutate({ id, ...body }, { onError: (e) => toast.error(errorMessage(e)) });
  };

  function onDragEnd(e: DragEndEvent) {
    if (!e.over) return;
    const activeId = String(e.active.id);
    const overId = String(e.over.id);
    if (activeId === overId) return;
    const body = reorderMove(topics, activeId, overId);
    if (!body) {
      toast.info("Drag a topic among others at the same level. Use Indent or Outdent to change its level.");
      return;
    }
    move(activeId, body);
  }

  const toggle = (id: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <div className="space-y-3">
      {topics.length ? (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
          <SortableContext items={rows.map((r) => r.topic.id)} strategy={verticalListSortingStrategy}>
            <ul
              className="divide-y divide-border rounded-lg border border-border bg-surface shadow-xs"
              aria-label="Topics"
            >
              {rows.map((n) => (
                <TopicRow
                  key={n.topic.id}
                  topic={n.topic}
                  depth={n.depth}
                  childCount={childCount.get(n.topic.id) ?? 0}
                  collapsed={collapsed.has(n.topic.id)}
                  goalId={subject.goal_id}
                  onToggle={() => toggle(n.topic.id)}
                  onOpen={() => onOpen(n.topic.id)}
                  onAddChild={() => {
                    setAddUnder(n.topic);
                    setCollapsed((prev) => {
                      const next = new Set(prev);
                      next.delete(n.topic.id);
                      return next;
                    });
                  }}
                  onMove={(dir) => move(n.topic.id, stepMove(topics, n.topic.id, dir))}
                  onIndent={() => move(n.topic.id, indentMove(topics, n.topic.id))}
                  onOutdent={() => move(n.topic.id, outdentMove(topics, n.topic.id))}
                  canIndent={!!indentMove(topics, n.topic.id)}
                  canOutdent={!!n.topic.parent_topic_id}
                />
              ))}
            </ul>
          </SortableContext>
        </DndContext>
      ) : (
        <EmptyState
          title="No topics yet"
          description="Add the topics of this subject. Nest subtopics under them and set prerequisites to unlock a study order."
        />
      )}
      <AddTopic subjectId={subject.id} parent={addUnder} onClearParent={() => setAddUnder(null)} />
    </div>
  );
}

function StatusIcon({ status }: { status: TopicStatus }) {
  if (status === "completed") return <Check className="size-3.5" aria-hidden />;
  if (status === "learning") return <CircleDot className="size-3.5" aria-hidden />;
  return <Circle className="size-3.5" aria-hidden />;
}

function TopicRow({
  topic: t,
  depth,
  childCount: children,
  collapsed,
  goalId,
  onToggle,
  onOpen,
  onAddChild,
  onMove,
  onIndent,
  onOutdent,
  canIndent,
  canOutdent,
}: {
  topic: Topic;
  depth: number;
  childCount: number;
  collapsed: boolean;
  goalId: string | null;
  onToggle: () => void;
  onOpen: () => void;
  onAddChild: () => void;
  onMove: (dir: -1 | 1) => void;
  onIndent: () => void;
  onOutdent: () => void;
  canIndent: boolean;
  canOutdent: boolean;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: t.id });
  const { updateTopic, deleteTopic } = useLearningMutations();
  const study = useStudyActions();
  const next = NEXT_STATUS[t.status];

  return (
    <li
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={cn("group flex items-center gap-1.5 bg-surface py-1.5 pr-2", isDragging && "relative z-10 shadow-lg")}
    >
      <button
        type="button"
        className="cursor-grab touch-none rounded p-1 text-muted/60 hover:text-text active:cursor-grabbing"
        aria-label={`Reorder ${t.title}`}
        {...attributes}
        {...listeners}
      >
        <GripVertical className="size-3.5" aria-hidden />
      </button>
      <div style={{ width: depth * 20 }} aria-hidden className="shrink-0" />
      {children ? (
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={!collapsed}
          aria-label={`${collapsed ? "Expand" : "Collapse"} ${t.title}`}
          className="rounded p-0.5 text-muted hover:text-text"
        >
          <ChevronRight className={cn("size-3.5 transition-transform", !collapsed && "rotate-90")} aria-hidden />
        </button>
      ) : (
        <span className="w-[18px] shrink-0" aria-hidden />
      )}
      <button
        type="button"
        onClick={() => updateTopic.mutate({ id: t.id, status: next }, { onError: (e) => toast.error(errorMessage(e)) })}
        title={`${STATUS_LABEL[t.status]}. Click to mark ${STATUS_LABEL[next].toLowerCase()}.`}
        aria-label={`${t.title}: ${STATUS_LABEL[t.status]}. Mark ${STATUS_LABEL[next].toLowerCase()}`}
        className={cn(
          "grid size-6 shrink-0 place-items-center rounded-full border transition-colors",
          t.status === "completed"
            ? "border-success bg-success-soft text-success"
            : t.status === "learning"
              ? "border-accent bg-accent-soft text-accent"
              : "border-border text-muted hover:border-accent",
        )}
      >
        <StatusIcon status={t.status} />
      </button>
      <button
        type="button"
        onClick={onOpen}
        className={cn(
          "min-w-0 flex-1 truncate rounded px-1.5 py-1 text-left text-sm hover:bg-surface-2",
          t.status === "completed" && "text-muted line-through decoration-muted/40",
        )}
      >
        {t.title}
        {children && collapsed ? <span className="ml-1.5 text-xs text-muted">({children})</span> : null}
      </button>
      <div className="hidden items-center gap-2 text-xs text-muted sm:flex">
        {t.state === "locked" ? (
          <span className="inline-flex items-center gap-1" title="A prerequisite isn't completed yet">
            <Lock className="size-3" aria-hidden /> Locked
          </span>
        ) : null}
        {t.has_notes ? <NotebookPen className="size-3.5" aria-label="Has notes" /> : null}
        {t.study_minutes ? <span className="tabular-nums">{minutesLabel(t.study_minutes)}</span> : null}
        {t.confidence ? (
          <span
            title={`Confidence: ${CONFIDENCE_LABEL[t.confidence]}`}
            className="inline-flex gap-0.5"
            aria-label={`Confidence ${t.confidence} of 5`}
          >
            {[1, 2, 3, 4, 5].map((i) => (
              <span key={i} className={cn("size-1.5 rounded-full", i <= t.confidence! ? "bg-accent" : "bg-border")} />
            ))}
          </span>
        ) : null}
      </div>
      <Menu>
        <MenuTrigger asChild>
          <Button variant="ghost" size="sm" aria-label={`Actions for ${t.title}`} className="px-1.5">
            <MoreHorizontal className="size-4" aria-hidden />
          </Button>
        </MenuTrigger>
        <MenuContent>
          <MenuItem icon={<Play className="size-3.5" />} onSelect={() => study.startFocus(t)}>
            Focus on it now
          </MenuItem>
          <MenuItem icon={<SquareCheckBig className="size-3.5" />} onSelect={() => study.createTask(t, { goalId })}>
            Add a study task
          </MenuItem>
          <MenuSeparator />
          <MenuItem icon={<ListPlus className="size-3.5" />} onSelect={onAddChild}>
            Add subtopic
          </MenuItem>
          <MenuItem icon={<ArrowUp className="size-3.5" />} onSelect={() => onMove(-1)}>
            Move up
          </MenuItem>
          <MenuItem icon={<ArrowDown className="size-3.5" />} onSelect={() => onMove(1)}>
            Move down
          </MenuItem>
          {canIndent ? (
            <MenuItem icon={<IndentIncrease className="size-3.5" />} onSelect={onIndent}>
              Indent (subtopic of the one above)
            </MenuItem>
          ) : null}
          {canOutdent ? (
            <MenuItem icon={<IndentDecrease className="size-3.5" />} onSelect={onOutdent}>
              Outdent
            </MenuItem>
          ) : null}
          <MenuSeparator />
          <MenuItem
            danger
            icon={<Trash2 className="size-3.5" />}
            onSelect={() => {
              if (window.confirm(`Delete “${t.title}”? Its subtopics move up a level.`))
                deleteTopic.mutate(t.id, { onError: (e) => toast.error(errorMessage(e)) });
            }}
          >
            Delete
          </MenuItem>
        </MenuContent>
      </Menu>
    </li>
  );
}

function AddTopic({
  subjectId,
  parent,
  onClearParent,
}: {
  subjectId: string;
  parent: Topic | null;
  onClearParent: () => void;
}) {
  const [title, setTitle] = useState("");
  const { createTopic } = useLearningMutations();

  function submit(e: FormEvent) {
    e.preventDefault();
    const value = title.trim();
    if (!value) return;
    createTopic.mutate(
      { subjectId, title: value, parent_topic_id: parent?.id ?? null },
      { onSuccess: () => setTitle(""), onError: (err) => toast.error(errorMessage(err)) },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-center gap-2">
      {parent ? (
        <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2 py-1 text-xs text-accent">
          Under {parent.title}
          <button
            type="button"
            onClick={onClearParent}
            aria-label="Add at the top level instead"
            className="rounded hover:text-text"
          >
            <X className="size-3" aria-hidden />
          </button>
        </span>
      ) : null}
      <Input
        aria-label={parent ? `New subtopic of ${parent.title}` : "New topic"}
        placeholder={parent ? "Subtopic title" : "Add a topic, e.g. Random variables"}
        value={title}
        maxLength={300}
        onChange={(e) => setTitle(e.target.value)}
        className="min-w-0 flex-1"
      />
      <Button type="submit" variant="secondary" loading={createTopic.isPending} disabled={!title.trim()}>
        <Plus className="size-4" aria-hidden /> Add
      </Button>
    </form>
  );
}
