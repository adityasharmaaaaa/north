"use client";

import { Plus } from "lucide-react";
import dynamic from "next/dynamic";

import { useQuickAdd } from "@/components/shell/quick-add";
import { Button } from "@/components/ui/button";
import { PageHeader, Skeleton } from "@/components/ui/feedback";

// FullCalendar measures the DOM; render it on the client only.
const CalendarView = dynamic(() => import("./calendar-view"), {
  ssr: false,
  loading: () => <Skeleton className="h-[720px]" />,
});

export function CalendarPage() {
  const add = useQuickAdd();
  return (
    <>
      <PageHeader
        title="Calendar"
        description="Events, work blocks and deadlines in one view."
        actions={
          <Button onClick={() => add.event()}>
            <Plus className="size-4" /> New event
          </Button>
        }
      />
      <CalendarView />
    </>
  );
}
