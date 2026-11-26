import { cn } from "@/lib/utils";

export function ProgressBar({
  value,
  marker,
  label,
  className,
  tone = "accent",
}: {
  value: number;
  /** Expected progress, drawn as a tick (used for goal health). */
  marker?: number | null;
  label: string;
  className?: string;
  tone?: "accent" | "success" | "warning" | "danger";
}) {
  const pct = Math.max(0, Math.min(1, value)) * 100;
  const color = { accent: "bg-accent", success: "bg-success", warning: "bg-warning", danger: "bg-danger" }[tone];
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(pct)}
      className={cn("relative h-1.5 w-full overflow-hidden rounded-full bg-surface-2", className)}
    >
      <div
        className={cn("h-full rounded-full transition-[width] duration-500 ease-out", color)}
        style={{ width: `${pct}%` }}
      />
      {marker != null ? (
        <div
          className="absolute top-0 h-full w-0.5 rounded-full bg-text/60"
          style={{ left: `${Math.min(1, marker) * 100}%` }}
          aria-hidden
        />
      ) : null}
    </div>
  );
}
