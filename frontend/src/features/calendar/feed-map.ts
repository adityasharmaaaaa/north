import type { EventInput } from "@fullcalendar/core";

import type { S } from "@/lib/api/client";

/** Map one feed item to a FullCalendar event. Due items are virtual: never draggable. */
export function toEventInput(item: S["FeedItem"]): EventInput {
  const classNames: string[] = [];
  let color = item.color ?? "var(--accent)";
  let textColor = "var(--accent-fg)";
  if (item.type === "work_block") {
    color = "var(--success)";
    textColor = "white";
    if (item.needs_review) classNames.push("ev-review");
    if (item.session_status && item.session_status !== "planned" && item.session_status !== "in_progress")
      classNames.push("ev-done");
  }
  if (item.type === "due") {
    color = item.overdue ? "var(--danger)" : "var(--warning)";
    textColor = "white";
    classNames.push("ev-due");
    if (item.task_status === "completed") classNames.push("ev-done");
  }
  if (item.type !== "due") classNames.push(item.flexibility === "fixed" ? "ev-fixed" : "ev-flexible");
  if (item.synced_with) classNames.push("ev-synced");

  const editable = item.type !== "due";
  return {
    id: item.id,
    title: item.type === "due" ? `⚑ ${item.title}` : item.title,
    allDay: item.all_day,
    start: item.all_day ? item.start_date! : item.start_at!,
    end: item.all_day ? item.end_date! : item.type === "due" ? undefined : item.end_at!,
    backgroundColor: color,
    borderColor: color,
    textColor,
    classNames,
    startEditable: editable,
    durationEditable: editable,
    extendedProps: { item },
  };
}

export function freeTimeInputs(slots: S["FreeSlotOut"][]): EventInput[] {
  return slots.map((s, i) => ({
    id: `free:${i}`,
    start: s.start,
    end: s.end,
    display: "background",
    classNames: ["free-time"],
    groupId: "free",
  }));
}
