"use client";

import { Bot, CalendarPlus, Plus, SquareCheckBig, Target } from "lucide-react";
import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { useAssistantPanel } from "@/features/assistant/assistant-panel";
import { EventFormDialog, type EventDefaults } from "@/features/calendar/event-form";
import { GoalFormDialog } from "@/features/goals/goal-form";
import { TaskFormDialog, type TaskDefaults } from "@/features/tasks/task-form";

type Open =
  | { kind: "task"; defaults?: TaskDefaults }
  | { kind: "goal"; parentId?: string | null }
  | { kind: "event"; defaults?: EventDefaults }
  | null;

interface QuickAdd {
  task: (defaults?: TaskDefaults) => void;
  goal: (parentId?: string | null) => void;
  event: (defaults?: EventDefaults) => void;
}

const Ctx = createContext<QuickAdd | null>(null);

/** One place that owns the create dialogs, so any page (or the top bar) can open them. */
export function QuickAddProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState<Open>(null);
  const value = useMemo<QuickAdd>(
    () => ({
      task: (defaults) => setOpen({ kind: "task", defaults }),
      goal: (parentId) => setOpen({ kind: "goal", parentId }),
      event: (defaults) => setOpen({ kind: "event", defaults }),
    }),
    [],
  );
  const close = (o: boolean) => !o && setOpen(null);
  return (
    <Ctx.Provider value={value}>
      {children}
      <TaskFormDialog
        open={open?.kind === "task"}
        onOpenChange={close}
        defaults={open?.kind === "task" ? open.defaults : undefined}
      />
      <GoalFormDialog
        open={open?.kind === "goal"}
        onOpenChange={close}
        parentId={open?.kind === "goal" ? open.parentId : undefined}
      />
      <EventFormDialog
        open={open?.kind === "event"}
        onOpenChange={close}
        defaults={open?.kind === "event" ? open.defaults : undefined}
      />
    </Ctx.Provider>
  );
}

export function useQuickAdd(): QuickAdd {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useQuickAdd outside QuickAddProvider");
  return ctx;
}

export function QuickAddMenu() {
  const add = useQuickAdd();
  const assistant = useAssistantPanel();
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button size="sm" aria-label="New item">
          <Plus className="size-4" aria-hidden />
          <span className="hidden sm:inline">New</span>
        </Button>
      </MenuTrigger>
      <MenuContent>
        <MenuItem icon={<SquareCheckBig className="size-4" />} onSelect={() => add.task()}>
          Task
        </MenuItem>
        <MenuItem icon={<Target className="size-4" />} onSelect={() => add.goal()}>
          Goal
        </MenuItem>
        <MenuItem icon={<CalendarPlus className="size-4" />} onSelect={() => add.event()}>
          Event
        </MenuItem>
        <MenuSeparator />
        <MenuItem icon={<Bot className="size-4" />} onSelect={() => assistant.open()}>
          Ask the assistant…
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}
