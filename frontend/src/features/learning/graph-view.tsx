"use client";

import { useMemo } from "react";

import { EmptyState } from "@/components/ui/feedback";
import { cn } from "@/lib/utils";

import type { SubjectDetail } from "./api";
import { layoutGraph, NODE_H, NODE_W, type GraphNodeIn } from "./graph";

const NODE_STYLE: Record<GraphNodeIn["state"], string> = {
  done: "fill-success-soft stroke-success",
  ready: "fill-accent-soft stroke-accent",
  locked: "fill-surface stroke-border",
  external: "fill-surface-2 stroke-border",
};

const LEGEND: { state: GraphNodeIn["state"]; label: string }[] = [
  { state: "ready", label: "Ready to study" },
  { state: "locked", label: "Locked (prerequisite open)" },
  { state: "done", label: "Completed" },
  { state: "external", label: "In another subject" },
];

function clip(label: string, max = 22) {
  return label.length > max ? `${label.slice(0, max - 1)}…` : label;
}

/** Prerequisite graph of a subject: topics left to right in study order. Topics with no
 * prerequisite links are listed beside it rather than drawn as loose boxes. */
export function GraphView({ subject, onOpen }: { subject: SubjectDetail; onOpen: (id: string) => void }) {
  const { layout, loose } = useMemo(() => {
    const linked = new Set<string>();
    for (const t of subject.topic_list) {
      if (t.prerequisite_ids.length) {
        linked.add(t.id);
        t.prerequisite_ids.forEach((p) => linked.add(p));
      }
    }
    const inSubject = new Set(subject.topic_list.map((t) => t.id));
    const nodes: GraphNodeIn[] = [
      ...subject.external_prerequisites
        .filter((x) => linked.has(x.id))
        .map((x) => ({
          id: x.id,
          label: `${x.title} · ${x.subject_name}`,
          state: "external" as const,
          prerequisites: [],
        })),
      ...subject.topic_list
        .filter((t) => linked.has(t.id))
        .map((t) => ({
          id: t.id,
          label: t.title,
          state: t.state,
          prerequisites: t.prerequisite_ids.filter((p) => inSubject.has(p) || linked.has(p)),
        })),
    ];
    return {
      layout: layoutGraph(nodes),
      loose: subject.topic_list.filter((t) => !linked.has(t.id)),
    };
  }, [subject]);

  if (!layout.nodes.length) {
    return (
      <EmptyState
        title="No prerequisites yet"
        description="Open a topic and add what it builds on. The graph then shows a study order, and Next up only suggests topics you're ready for."
      />
    );
  }

  const label = (id: string) => layout.nodes.find((n) => n.id === id)?.label ?? "";

  return (
    <div className="space-y-3">
      <ul className="flex flex-wrap gap-3 text-xs text-muted" aria-label="Legend">
        {LEGEND.map((l) => (
          <li key={l.state} className="inline-flex items-center gap-1.5">
            <svg width="14" height="10" aria-hidden>
              <rect x="0.5" y="0.5" width="13" height="9" rx="2" className={cn("stroke-1", NODE_STYLE[l.state])} />
            </svg>
            {l.label}
          </li>
        ))}
      </ul>
      <div className="overflow-x-auto rounded-lg border border-border bg-surface p-2 shadow-xs">
        <svg
          width={layout.width}
          height={layout.height}
          role="img"
          aria-labelledby="graph-title graph-desc"
          className="block"
        >
          <title id="graph-title">{subject.name} prerequisite graph</title>
          <desc id="graph-desc">
            {layout.edges.map((e) => `${label(e.from)} comes before ${label(e.to)}`).join(". ")}
          </desc>
          <defs>
            <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M0,0 L8,4 L0,8 z" className="fill-muted" />
            </marker>
          </defs>
          {layout.edges.map((e) => (
            <path
              key={`${e.from}-${e.to}`}
              d={e.d}
              className="fill-none stroke-muted/60"
              strokeWidth={1.25}
              markerEnd="url(#arrow)"
            />
          ))}
          {layout.nodes.map((n) => {
            const clickable = n.state !== "external";
            return (
              <g
                key={n.id}
                transform={`translate(${n.x} ${n.y})`}
                className={cn(
                  clickable &&
                    "cursor-pointer focus:outline-none [&:focus-visible>rect]:stroke-ring [&:focus-visible>rect]:stroke-2",
                )}
                {...(clickable
                  ? {
                      role: "button",
                      tabIndex: 0,
                      "aria-label": `${n.label}, ${n.state}`,
                      onClick: () => onOpen(n.id),
                      onKeyDown: (ev: React.KeyboardEvent) => {
                        if (ev.key === "Enter" || ev.key === " ") {
                          ev.preventDefault();
                          onOpen(n.id);
                        }
                      },
                    }
                  : {})}
              >
                <rect width={NODE_W} height={NODE_H} rx={6} className={cn("stroke-1", NODE_STYLE[n.state])} />
                <text
                  x={10}
                  y={NODE_H / 2}
                  dominantBaseline="central"
                  className={cn(
                    "text-[12px]",
                    n.state === "done" || n.state === "external" ? "fill-muted" : "fill-text",
                  )}
                >
                  {clip(n.label)}
                  <title>{n.label}</title>
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      {loose.length ? (
        <p className="text-xs text-muted">Not linked yet: {loose.map((t) => t.title).join(", ")}.</p>
      ) : null}
    </div>
  );
}
