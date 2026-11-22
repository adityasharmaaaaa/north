"use client";

import type { SelectHTMLAttributes } from "react";

import { Select } from "@/components/ui/input";

import { useAllTopics } from "./api";

/** A topic picker grouped by subject, for the task form and the focus timer. */
export function TopicSelect({
  value,
  onChange,
  emptyLabel = "No topic",
  ...props
}: Omit<SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange"> & {
  value: string;
  onChange: (id: string) => void;
  emptyLabel?: string;
}) {
  const { data, isLoading } = useAllTopics();
  const groups = new Map<string, { id: string; title: string }[]>();
  for (const t of data ?? []) {
    const list = groups.get(t.subject_name) ?? [];
    list.push({ id: t.id, title: t.title });
    groups.set(t.subject_name, list);
  }
  return (
    <Select value={value} onChange={(e) => onChange(e.target.value)} {...props}>
      <option value="">{isLoading ? "Loading topics…" : emptyLabel}</option>
      {[...groups].map(([subject, topics]) => (
        <optgroup key={subject} label={subject}>
          {topics.map((t) => (
            <option key={t.id} value={t.id}>
              {t.title}
            </option>
          ))}
        </optgroup>
      ))}
    </Select>
  );
}
