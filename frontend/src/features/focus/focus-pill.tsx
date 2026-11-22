"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";
import { toast } from "sonner";

import { useSettings } from "@/features/me/api";
import { cn } from "@/lib/utils";

import { alertUser } from "./alerts";
import { useCurrentFocus, useFocusMutations } from "./api";
import { breakMinutes, clock, pomodoroConfig, timerView } from "./timer";
import { useNow } from "./use-now";

/** The running timer in the top bar, on every page. It also drives the timer's side
 * effects (starting the pomodoro break, chimes), so they happen wherever you are. */
export function FocusPill() {
  const { data: session } = useCurrentFocus();
  const { data: settings } = useSettings();
  const now = useNow(!!session);
  const m = useFocusMutations();
  const fired = useRef(new Set<string>());
  const cfg = pomodoroConfig(settings);
  const view = session ? timerView(session, now, cfg) : null;

  useEffect(() => {
    if (!session || !view) return;
    const once = (key: string, run: () => void) => {
      const k = `${session.id}:${key}`;
      if (!fired.current.has(k)) {
        fired.current.add(k);
        run();
      }
    };
    if (view.roundDone && !m.pause.isPending) {
      once(`round:${session.cycles}`, () => {
        const mins = breakMinutes(session.cycles + 1, cfg);
        alertUser("Round done", `Take a ${mins}-minute break.`);
        toast(`Round ${session.cycles + 1} done — ${mins}-minute break.`);
        m.pause.mutate(session.id);
      });
    } else if (view.phase === "break_over") {
      once(`break:${session.cycles}`, () => {
        alertUser("Break's over", "Start the next round when you're ready.");
        toast("Break's over — start the next round when you're ready.");
      });
    } else if (view.phase === "overtime") {
      once("overtime", () => {
        alertUser("Time's up", "Your countdown has finished.");
        toast("Countdown finished. Keep going or stop and reflect.");
      });
    }
  });

  if (!session || !view) return null;
  const resting = view.phase === "break" || view.phase === "break_over" || view.phase === "paused";
  return (
    <Link
      href="/focus"
      className={cn(
        "inline-flex h-8 items-center gap-2 rounded-full border px-3 text-xs font-medium tabular-nums transition-colors",
        resting
          ? "border-border bg-surface-2 text-muted hover:text-text"
          : "border-accent/40 bg-accent-soft text-accent hover:border-accent",
      )}
    >
      <span className={cn("size-2 rounded-full", resting ? "bg-muted" : "animate-pulse bg-accent")} aria-hidden />
      <span className="sr-only">Focus timer: </span>
      <span className="hidden sm:inline">{view.label}</span>
      <span>{clock(view.seconds)}</span>
    </Link>
  );
}
