"use client";

import { Plus } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { useQuickAdd } from "@/components/shell/quick-add";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/feedback";
import { TabList, TabPanel, Tabs } from "@/components/ui/tabs";

import { KanbanBoard } from "./kanban";
import { TaskHistory } from "./task-history";
import { TaskList } from "./task-list";
import { TaskSheet } from "./task-sheet";

/** Open-task state lives in the URL (?task=…), so other pages can link straight to a task. */
export function useTaskParam() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const set = (key: string, value: string | null) => {
    const next = new URLSearchParams(params.toString());
    if (value) next.set(key, value);
    else next.delete(key);
    const qs = next.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };
  return { taskId: params.get("task"), view: params.get("view") ?? "list", set };
}

function View() {
  const { taskId, view, set } = useTaskParam();
  const add = useQuickAdd();
  const open = (id: string) => set("task", id);
  return (
    <>
      <PageHeader
        title="Tasks"
        description="Everything you need to do, in one list."
        actions={
          <Button onClick={() => add.task()}>
            <Plus className="size-4" /> New task
          </Button>
        }
      />
      <Tabs value={view} onValueChange={(v) => set("view", v === "list" ? null : v)}>
        <div className="mb-4">
          <TabList
            items={[
              { value: "list", label: "List" },
              { value: "board", label: "Board" },
              { value: "history", label: "Completed" },
            ]}
          />
        </div>
        <TabPanel value="list">
          <TaskList onOpen={open} />
        </TabPanel>
        <TabPanel value="board">
          <KanbanBoard onOpen={open} />
        </TabPanel>
        <TabPanel value="history">
          <TaskHistory onOpen={open} />
        </TabPanel>
      </Tabs>
      <TaskSheet taskId={taskId} onClose={() => set("task", null)} onOpen={open} />
    </>
  );
}

export function TasksView() {
  return (
    <Suspense>
      <View />
    </Suspense>
  );
}
