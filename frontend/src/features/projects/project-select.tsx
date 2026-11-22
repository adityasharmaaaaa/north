"use client";

import { Select } from "@/components/ui/input";

import { useProjects } from "./api";

/** Picks one of your projects. Archived projects only show when already selected. */
export function ProjectSelect({ id, value, onChange }: { id: string; value: string; onChange: (id: string) => void }) {
  const projects = useProjects(["idea", "active", "paused", "shipped", "archived"]);
  return (
    <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">No project</option>
      {projects.data
        ?.filter((p) => p.status !== "archived" || p.id === value)
        .map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
    </Select>
  );
}
