"use client";

import type { DatesSetArg, DateSelectArg, EventClickArg, EventDropArg, EventInput } from "@fullcalendar/core";
import dayGridPlugin from "@fullcalendar/daygrid";
import interactionPlugin, { Draggable, type DropArg, type EventResizeDoneArg } from "@fullcalendar/interaction";
import listPlugin from "@fullcalendar/list";
import luxonPlugin from "@fullcalendar/luxon3";
import FullCalendar from "@fullcalendar/react";
import timeGridPlugin from "@fullcalendar/timegrid";
import { GripVertical } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { useQuickAdd } from "@/components/shell/quick-add";
import { Card } from "@/components/ui/card";
import { useSettings, useTimezone } from "@/features/me/api";
import { useTaskMutations, useTasks } from "@/features/tasks/api";
import { TaskSheet } from "@/features/tasks/task-sheet";
import { errorMessage, type S } from "@/lib/api/client";
import { minutesLabel } from "@/lib/utils";

import { useEventMutations, useFeed, useFreeTime } from "./api";
import { EventSheet } from "./event-sheet";
import { freeTimeInputs, toEventInput } from "./feed-map";
import { askScope, ScopeDialog, type ScopeRequest } from "./scope-dialog";

type MoveInfo = EventDropArg | EventResizeDoneArg;

export default function CalendarView() {
  const tz = useTimezone();
  const settings = useSettings();
  const [range, setRange] = useState<{ start: string; end: string; view: string } | null>(null);
  const feed = useFeed(range?.start ?? null, range?.end ?? null);
  const showFree = !!range && range.view.startsWith("timeGrid");
  // Free time only matters from now on; clip the window (rounded to the quarter hour so the
  // query key stays stable between renders).
  const freeStart = range ? maxIso(range.start, quarterHour()) : null;
  const freeOn = showFree && !!freeStart && freeStart < range.end;
  const free = useFreeTime(freeOn ? freeStart : null, freeOn ? range.end : null);
  const { update } = useEventMutations();
  const { schedule } = useTaskMutations();
  const add = useQuickAdd();
  const [scopeReq, setScopeReq] = useState<ScopeRequest | null>(null);
  const [eventItem, setEventItem] = useState<S["FeedItem"] | null>(null);
  const [taskId, setTaskId] = useState<string | null>(null);
  const [narrow, setNarrow] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(max-width: 640px)");
    const sync = () => setNarrow(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  const events = useMemo<EventInput[]>(
    () => [...(feed.data ?? []).map(toEventInput), ...(freeOn ? freeTimeInputs(free.data?.slots ?? []) : [])],
    [feed.data, free.data, freeOn],
  );

  async function onMove(info: MoveInfo) {
    const item = info.event.extendedProps.item as S["FeedItem"] | undefined;
    if (!item?.event_id) return info.revert();
    const choice = await askScope(
      setScopeReq,
      "move",
      item.is_recurring,
      item.flexibility === "fixed" && item.type === "event",
    );
    if (!choice) return info.revert();
    const ev = info.event;
    const allDay = ev.allDay;
    const times = allDay
      ? { all_day: true, start_date: ev.startStr.slice(0, 10), end_date: (ev.endStr || ev.startStr).slice(0, 10) }
      : {
          all_day: false,
          start_at: ev.start!.toISOString(),
          end_at: (ev.end ?? new Date(ev.start!.getTime() + 60 * 60_000)).toISOString(),
        };
    if (allDay && times.end_date === times.start_date) delete (times as { end_date?: string }).end_date;
    try {
      await update.mutateAsync({
        id: item.event_id,
        scope: choice.scope,
        occurrenceStart: item.occurrence_start,
        confirm_fixed: choice.confirmFixed,
        ...(item.type === "work_block" ? { start_at: times.start_at, end_at: times.end_at } : times),
      });
    } catch (err) {
      info.revert();
      toast.error(errorMessage(err));
    }
  }

  function onClick(info: EventClickArg) {
    const item = info.event.extendedProps.item as S["FeedItem"] | undefined;
    if (!item) return;
    if (item.type === "event") setEventItem(item);
    else if (item.task_id) setTaskId(item.task_id);
  }

  function onSelect(info: DateSelectArg) {
    add.event({ start: info.start.toISOString(), end: info.end.toISOString(), allDay: info.allDay });
    info.view.calendar.unselect();
  }

  async function onDrop(info: DropArg) {
    const taskIdAttr = info.draggedEl.dataset.taskId;
    const minutes = Number(info.draggedEl.dataset.minutes ?? 60);
    if (!taskIdAttr || info.allDay) {
      if (info.allDay) toast.info("Drop the task onto a time slot to schedule it.");
      return;
    }
    const start = info.date;
    const end = new Date(start.getTime() + minutes * 60_000);
    try {
      await schedule.mutateAsync({ id: taskIdAttr, start_at: start.toISOString(), end_at: end.toISOString() });
      toast.success("Scheduled");
    } catch {
      /* toast shown by the mutation cache */
    }
  }

  return (
    <div className="flex flex-col gap-4 xl:flex-row">
      <Card className="min-w-0 flex-1 p-3 sm:p-4">
        <FullCalendar
          plugins={[luxonPlugin, dayGridPlugin, timeGridPlugin, listPlugin, interactionPlugin]}
          timeZone={tz}
          initialView={narrow ? "timeGridDay" : "timeGridWeek"}
          headerToolbar={{
            left: "prev,next today",
            center: "title",
            right: "timeGridDay,timeGridWeek,dayGridMonth,listWeek",
          }}
          buttonText={{
            today: "Today",
            day: "Day",
            week: "Week",
            month: "Month",
            list: "Agenda",
            prev: "‹",
            next: "›",
          }}
          // Text glyphs with explicit names: FullCalendar's icon fonts are unlabeled role="img".
          buttonIcons={false}
          buttonHints={{ prev: "Previous $0", next: "Next $0", today: "Go to today" }}
          firstDay={((settings.data?.week_starts_on ?? 0) + 1) % 7}
          height="auto"
          contentHeight={narrow ? 600 : 720}
          slotMinTime="06:00:00"
          scrollTime="08:00:00"
          nowIndicator
          selectable
          selectMirror
          editable
          droppable
          eventResizableFromStart
          dayMaxEvents
          slotDuration="00:30:00"
          snapDuration="00:15:00"
          eventTimeFormat={{ hour: "2-digit", minute: "2-digit", hour12: false }}
          slotLabelFormat={{ hour: "2-digit", minute: "2-digit", hour12: false }}
          events={events}
          datesSet={(arg: DatesSetArg) =>
            setRange({ start: arg.start.toISOString(), end: arg.end.toISOString(), view: arg.view.type })
          }
          eventAllow={(span, ev) => {
            const item = ev?.extendedProps.item as S["FeedItem"] | undefined;
            return !(item?.type === "work_block" && span.allDay);
          }}
          eventDrop={(info) => void onMove(info)}
          eventResize={(info) => void onMove(info)}
          eventClick={onClick}
          select={onSelect}
          drop={(info) => void onDrop(info)}
        />
        <Legend />
      </Card>
      <TaskPanel />
      <ScopeDialog request={scopeReq} />
      <EventSheet item={eventItem} onClose={() => setEventItem(null)} />
      <TaskSheet taskId={taskId} onClose={() => setTaskId(null)} onOpen={setTaskId} />
    </div>
  );
}

function quarterHour(): string {
  const q = 15 * 60_000;
  return new Date(Math.floor(Date.now() / q) * q).toISOString();
}

function maxIso(a: string, b: string): string {
  return new Date(a) > new Date(b) ? a : b;
}

function Legend() {
  const items = [
    ["var(--accent)", "Event"],
    ["var(--success)", "Work block"],
    ["var(--warning)", "Deadline"],
  ] as const;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-muted">
      {items.map(([c, l]) => (
        <span key={l} className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm" style={{ background: c }} /> {l}
        </span>
      ))}
      <span className="flex items-center gap-1.5">
        <span className="size-2.5 rounded-sm bg-success/20" /> Free time
      </span>
      <span>Solid edge = fixed · dashed = flexible</span>
    </div>
  );
}

/** Open tasks you can drag onto the grid to create a work session. */
function TaskPanel() {
  const ref = useRef<HTMLUListElement>(null);
  const { data } = useTasks({
    status: ["todo", "in_progress", "backlog", "blocked"],
    top_level: true,
    order: "priority",
    limit: 50,
  });

  useEffect(() => {
    if (!ref.current) return;
    const draggable = new Draggable(ref.current, {
      itemSelector: "[data-task-id]",
      eventData: (el) => ({
        title: el.dataset.title,
        duration: { minutes: Number(el.dataset.minutes ?? 60) },
        create: false,
        backgroundColor: "var(--success)",
      }),
    });
    return () => draggable.destroy();
  }, []);

  return (
    <Card className="w-full shrink-0 p-4 xl:w-72">
      <h2 className="text-sm font-semibold">Schedule a task</h2>
      <p className="mb-3 text-xs text-muted">Drag onto a time slot to create a work block.</p>
      <ul ref={ref} className="flex max-h-[640px] flex-col gap-1.5 overflow-y-auto">
        {data?.items.map((t) => {
          const minutes = Math.min(t.estimated_minutes ?? 60, 240);
          return (
            <li
              key={t.id}
              data-task-id={t.id}
              data-title={t.title}
              data-minutes={minutes}
              className="flex cursor-grab items-center gap-2 rounded-md border border-border bg-surface px-2.5 py-2 text-sm hover:border-accent/50 active:cursor-grabbing"
            >
              <GripVertical className="size-3.5 shrink-0 text-muted" aria-hidden />
              <span className="flex-1 truncate">{t.title}</span>
              <span className="text-xs text-muted">{minutesLabel(minutes)}</span>
            </li>
          );
        })}
        {data && !data.items.length ? <li className="text-xs text-muted">No open tasks.</li> : null}
      </ul>
    </Card>
  );
}
