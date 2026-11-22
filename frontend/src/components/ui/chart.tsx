import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/** Charts are drawn with plain elements and token colours. The drawing is hidden from
 * assistive tech; each chart carries the same numbers as a visually hidden table. */
export function ChartFigure({
  label,
  table,
  children,
  className,
}: {
  label: string;
  table: { columns: string[]; rows: ReactNode[][] };
  children: ReactNode;
  className?: string;
}) {
  return (
    <figure className={cn("min-w-0", className)}>
      <div aria-hidden>{children}</div>
      <table className="sr-only">
        <caption>{label}</caption>
        <thead>
          <tr>
            {table.columns.map((c) => (
              <th key={c} scope="col">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((r, i) => (
            <tr key={i}>
              {r.map((cell, j) =>
                j === 0 ? (
                  <th key={j} scope="row">
                    {cell}
                  </th>
                ) : (
                  <td key={j}>{cell}</td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

export type Segment = { key: string; value: number; className: string; title?: string };
export type Column = { key: string; label: string; segments: Segment[]; title?: string };

/** Vertical stacked bars, one column per period, oldest on the left. */
export function StackedBars({
  columns,
  height = 140,
  max,
  labelEvery = 1,
}: {
  columns: Column[];
  height?: number;
  max?: number;
  labelEvery?: number;
}) {
  const top = Math.max(max ?? 0, ...columns.map((c) => c.segments.reduce((s, x) => s + x.value, 0)), 1);
  return (
    <div>
      <div className="flex items-end gap-1 border-b border-border" style={{ height }}>
        {columns.map((c) => (
          <div key={c.key} className="flex h-full min-w-0 flex-1 flex-col-reverse" title={c.title}>
            {c.segments.map((s) =>
              s.value > 0 ? (
                <div
                  key={s.key}
                  className={cn("w-full last:rounded-t-sm", s.className)}
                  style={{ height: `${(s.value / top) * 100}%` }}
                  title={s.title}
                />
              ) : null,
            )}
          </div>
        ))}
      </div>
      <div className="mt-1 flex gap-1">
        {columns.map((c, i) => (
          <span key={c.key} className="min-w-0 flex-1 truncate text-center text-[10px] text-muted tabular-nums">
            {(columns.length - 1 - i) % labelEvery === 0 ? c.label : ""}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Horizontal bars with a label and a value, longest first is up to the caller. */
export function HBars({
  rows,
  className,
}: {
  rows: { key: string; label: ReactNode; value: number; display: string; barClassName?: string }[];
  className?: string;
}) {
  const top = Math.max(...rows.map((r) => r.value), 1);
  return (
    <ul className={cn("space-y-2", className)}>
      {rows.map((r) => (
        <li key={r.key} className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-3 text-sm">
          <span className="truncate">{r.label}</span>
          <span className="h-2 rounded-full bg-surface-2">
            <span
              className={cn("block h-full rounded-full", r.barClassName ?? "bg-accent")}
              style={{ width: `${(r.value / top) * 100}%` }}
            />
          </span>
          <span className="text-xs text-muted tabular-nums">{r.display}</span>
        </li>
      ))}
    </ul>
  );
}

/** A single headline number with a caption, for the top of an insights page. */
export function Metric({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-border bg-surface p-4 shadow-xs">
      <p className="text-xs text-muted">{label}</p>
      <p className="mt-1.5 text-2xl font-semibold tabular-nums">{value}</p>
      {hint ? <p className="mt-0.5 text-xs text-muted">{hint}</p> : null}
    </div>
  );
}

/** Background for a 0..1 intensity, mixed from the accent token (0 is an empty cell). */
export function heatStyle(level: number): { backgroundColor: string } {
  if (level <= 0) return { backgroundColor: "var(--surface-2)" };
  const pct = Math.round(18 + Math.min(level, 1) * 82);
  return { backgroundColor: `color-mix(in oklch, var(--accent) ${pct}%, var(--surface-2))` };
}

/** Side-by-side bars per period (e.g. planned vs actual). */
export function PairedBars({
  columns,
  height = 140,
  labelEvery = 1,
  max,
}: {
  columns: { key: string; label: string; values: { value: number; className: string }[] }[];
  height?: number;
  labelEvery?: number;
  /** A fixed top for the scale (e.g. 5 for a 1-5 rating); otherwise the largest value. */
  max?: number;
}) {
  const top = max ?? Math.max(...columns.flatMap((c) => c.values.map((v) => v.value)), 1);
  return (
    <div>
      <div className="flex items-end gap-1.5 border-b border-border" style={{ height }}>
        {columns.map((c) => (
          <div key={c.key} className="flex h-full min-w-0 flex-1 items-end justify-center gap-px">
            {c.values.map((v, i) => (
              <div
                key={i}
                className={cn("w-1/2 max-w-3 rounded-t-sm", v.className)}
                style={{ height: `${(v.value / top) * 100}%` }}
              />
            ))}
          </div>
        ))}
      </div>
      <div className="mt-1 flex gap-1.5">
        {columns.map((c, i) => (
          <span key={c.key} className="min-w-0 flex-1 truncate text-center text-[10px] text-muted tabular-nums">
            {(columns.length - 1 - i) % labelEvery === 0 ? c.label : ""}
          </span>
        ))}
      </div>
    </div>
  );
}

export function LegendItem({ className, children }: { className: string; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-muted">
      <span className={cn("size-2.5 rounded-sm", className)} aria-hidden />
      {children}
    </span>
  );
}

/** A small segmented control (pressed buttons) for ranges and metrics. */
export function Segmented<T extends string | number>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-md border border-border bg-surface p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
          className="rounded px-2.5 py-1 text-xs text-muted transition-colors aria-pressed:bg-surface-2 aria-pressed:text-text aria-pressed:shadow-xs"
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export const RANGES = [
  { value: 4, label: "4 weeks" },
  { value: 12, label: "12 weeks" },
  { value: 26, label: "26 weeks" },
];

export type LineSeries = {
  key: string;
  /** Stroke colour as a token class, e.g. "stroke-accent". */
  className: string;
  points: { x: number; y: number }[];
  dashed?: boolean;
};

/** Lines over a shared x range (e.g. days as timestamps). Scales to the container width;
 * the y range pads the data so a flat series still shows. */
export function LineChart({
  series,
  height = 150,
  yLabel,
  xLabels,
  invert,
}: {
  series: LineSeries[];
  height?: number;
  /** Formats the min and max shown on the left. */
  yLabel: (y: number) => string;
  /** Text under the left and right ends. */
  xLabels: [string, string];
  /** Smaller is better (pace): draw it higher. */
  invert?: boolean;
}) {
  const all = series.flatMap((s) => s.points);
  if (!all.length) return null;
  const xs = all.map((p) => p.x);
  const ys = all.map((p) => p.y);
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)];
  const pad = Math.max((Math.max(...ys) - Math.min(...ys)) * 0.1, Math.abs(Math.max(...ys)) * 0.01, 0.5);
  const [y0, y1] = [Math.min(...ys) - pad, Math.max(...ys) + pad];
  const px = (x: number) => (x1 === x0 ? 50 : ((x - x0) / (x1 - x0)) * 100);
  const py = (y: number) => {
    const t = (y - y0) / (y1 - y0);
    return (invert ? t : 1 - t) * 100;
  };
  return (
    <div>
      <div className="flex gap-2">
        <div className="flex w-14 shrink-0 flex-col justify-between text-right text-[10px] text-muted tabular-nums">
          <span>{yLabel(invert ? y0 : y1)}</span>
          <span>{yLabel(invert ? y1 : y0)}</span>
        </div>
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          className="w-full overflow-visible border-b border-l border-border"
          style={{ height }}
        >
          {series.map((s) =>
            s.points.length === 1 ? (
              <line
                key={s.key}
                x1={px(s.points[0]!.x) - 0.8}
                x2={px(s.points[0]!.x) + 0.8}
                y1={py(s.points[0]!.y)}
                y2={py(s.points[0]!.y)}
                className={s.className}
                strokeWidth={6}
                strokeLinecap="round"
                vectorEffect="non-scaling-stroke"
              />
            ) : (
              <polyline
                key={s.key}
                fill="none"
                className={s.className}
                strokeWidth={2}
                strokeLinejoin="round"
                strokeDasharray={s.dashed ? "4 3" : undefined}
                vectorEffect="non-scaling-stroke"
                points={s.points.map((p) => `${px(p.x)},${py(p.y)}`).join(" ")}
              />
            ),
          )}
        </svg>
      </div>
      <div className="mt-1 ml-16 flex justify-between text-[10px] text-muted">
        <span>{xLabels[0]}</span>
        <span>{xLabels[1]}</span>
      </div>
    </div>
  );
}
