"use client";

import * as D from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import {
  Bot,
  CalendarPlus,
  CornerDownLeft,
  FolderKanban,
  GraduationCap,
  ListChecks,
  NotebookText,
  Search,
  SquareCheckBig,
  SunMoon,
  Target,
  Timer,
  type LucideIcon,
} from "lucide-react";
import { useTheme } from "next-themes";
import { useRouter } from "next/navigation";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";

import { useAssistantPanel } from "@/features/assistant/assistant-panel";
import { api, unwrap, type S } from "@/lib/api/client";
import { cn } from "@/lib/utils";

import { NAV } from "./nav";
import { useQuickAdd } from "./quick-add";

export interface Command {
  id: string;
  group: "Actions" | "Go to" | "Results";
  label: string;
  hint?: string | null;
  icon: LucideIcon;
  run: () => void;
}

const KIND_ICON: Record<S["SearchItem"]["kind"], LucideIcon> = {
  task: SquareCheckBig,
  goal: Target,
  project: FolderKanban,
  note: NotebookText,
  topic: GraduationCap,
  habit: ListChecks,
};

/** Does `label` contain every word of `q` (in any order)? */
export function fuzzyMatch(label: string, q: string): boolean {
  const text = label.toLowerCase();
  return q
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((w) => text.includes(w));
}

export function isPaletteShortcut(e: Pick<globalThis.KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey">) {
  return (e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k";
}

/** Ctrl/⌘ K anywhere: actions, pages and your tasks, goals, projects, notes, topics and
 * habits, all from the keyboard. */
export function CommandPalette() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (isPaletteShortcut(e)) {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    const onOpen = () => setOpen(true);
    window.addEventListener("keydown", onKey);
    window.addEventListener("open-command-palette", onOpen);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("open-command-palette", onOpen);
    };
  }, []);

  return (
    <D.Root open={open} onOpenChange={setOpen}>
      <D.Portal>
        <D.Overlay className="animate-north-fade fixed inset-0 z-40 bg-black/45 backdrop-blur-xs" />
        <D.Content
          className="animate-north-palette fixed top-[12vh] left-1/2 z-50 w-[calc(100vw-2rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-xl border border-border bg-surface shadow-[var(--shadow-elevated)] focus:outline-none dark:ring-1 dark:ring-inset dark:ring-white/[0.06]"
          aria-describedby={undefined}
        >
          <D.Title className="sr-only">Command palette</D.Title>
          {open ? <Palette onClose={() => setOpen(false)} /> : null}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

function Palette({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const add = useQuickAdd();
  const assistant = useAssistantPanel();
  const { resolvedTheme, setTheme } = useTheme();
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const listId = useId();
  const listRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 120);
    return () => clearTimeout(t);
  }, [text]);

  const search = useQuery({
    queryKey: ["search", q],
    queryFn: () => unwrap(api.GET("/api/v1/search", { params: { query: { q, limit: 12 } } })),
    staleTime: 10_000,
  });

  const go = (href: string) => () => router.push(href);
  const commands = useMemo<Command[]>(() => {
    const actions: Command[] = [
      { id: "a-task", group: "Actions", label: "New task", icon: SquareCheckBig, run: () => add.task() },
      { id: "a-goal", group: "Actions", label: "New goal", icon: Target, run: () => add.goal() },
      { id: "a-event", group: "Actions", label: "New event", icon: CalendarPlus, run: () => add.event() },
      {
        id: "a-note",
        group: "Actions",
        label: "New note",
        icon: NotebookText,
        run: () =>
          void unwrap(api.POST("/api/v1/notes", { body: { kind: "quick" } })).then((n) =>
            router.push(`/notes/${n.id}?edit=1`),
          ),
      },
      { id: "a-focus", group: "Actions", label: "Start a focus session", icon: Timer, run: go("/focus") },
      {
        id: "a-theme",
        group: "Actions",
        label: `Switch to ${resolvedTheme === "dark" ? "light" : "dark"} theme`,
        icon: SunMoon,
        run: () => setTheme(resolvedTheme === "dark" ? "light" : "dark"),
      },
    ];
    const pages: Command[] = NAV.map((n) => ({
      id: `p-${n.href}`,
      group: "Go to",
      label: n.label,
      icon: n.icon,
      run: go(n.href),
    }));
    const filtered = [...actions, ...pages].filter((c) => !q || fuzzyMatch(c.label, q));
    const results: Command[] = (search.data?.items ?? []).map((i) => ({
      id: `r-${i.kind}-${i.id}`,
      group: "Results",
      label: i.title,
      hint: [i.kind, i.subtitle].filter(Boolean).join(" · "),
      icon: KIND_ICON[i.kind],
      run: go(i.href),
    }));
    const ask: Command[] = q
      ? [{ id: "a-ask", group: "Actions", label: `Ask the assistant: “${q}”`, icon: Bot, run: () => assistant.open(q) }]
      : [];
    // With text, matches come first; without, actions and recent items.
    return q ? [...results, ...filtered, ...ask] : [...filtered.slice(0, 6), ...results, ...filtered.slice(6)];
    // go is stable enough per render; commands rebuild when their inputs change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, search.data, resolvedTheme]);

  useEffect(() => {
    listRef.current?.querySelector(`[data-index="${active}"]`)?.scrollIntoView?.({ block: "nearest" });
  }, [active]);

  const run = (c: Command | undefined) => {
    if (!c) return;
    onClose();
    c.run();
  };

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => Math.min(a + 1, commands.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      run(commands[active]);
    } else if (e.key === "Home") {
      setActive(0);
    } else if (e.key === "End") {
      setActive(commands.length - 1);
    }
  };

  let lastGroup: string | null = null;
  return (
    <div>
      <div className="flex items-center gap-2.5 border-b border-border/80 px-3.5">
        <Search className="size-4 shrink-0 text-accent" aria-hidden />
        <input
          autoFocus
          role="combobox"
          aria-expanded="true"
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={commands[active] ? `${listId}-${active}` : undefined}
          aria-label="Search or run a command"
          placeholder="Search tasks, goals, notes… or type a command"
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setActive(0);
          }}
          onKeyDown={onKey}
          className="h-12 w-full bg-transparent text-sm outline-none placeholder:text-muted/70"
        />
        <kbd className="hidden shrink-0 rounded border border-border bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] text-muted sm:inline">
          Esc
        </kbd>
      </div>
      <ul ref={listRef} id={listId} role="listbox" aria-label="Commands" className="max-h-[60vh] overflow-y-auto p-1.5">
        {commands.map((c, i) => {
          const header = c.group !== lastGroup ? c.group : null;
          lastGroup = c.group;
          const Icon = c.icon;
          const selected = i === active;
          return (
            <li key={c.id} role="presentation">
              {header ? (
                <div
                  role="presentation"
                  className="px-2.5 pt-2.5 pb-1 text-[10px] font-semibold tracking-wider text-muted/75 uppercase"
                >
                  {header}
                </div>
              ) : null}
              <div
                id={`${listId}-${i}`}
                role="option"
                aria-selected={selected}
                data-index={i}
                onMouseMove={() => setActive(i)}
                onClick={() => run(c)}
                className={cn(
                  "flex cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors",
                  selected && "bg-accent-soft/75 text-text",
                )}
              >
                <Icon className={cn("size-4 shrink-0", selected ? "text-accent" : "text-muted")} aria-hidden />
                <span className="min-w-0 truncate">{c.label}</span>
                {c.hint ? <span className="ml-auto shrink-0 text-[11px] text-muted">{c.hint}</span> : null}
                {selected ? <CornerDownLeft className="size-3.5 shrink-0 text-accent" aria-hidden /> : null}
              </div>
            </li>
          );
        })}
        {!commands.length ? (
          <li role="presentation" className="px-3 py-6 text-center text-sm text-muted">
            {search.isFetching ? "Searching…" : "Nothing matches."}
          </li>
        ) : null}
      </ul>
    </div>
  );
}

/** The header's search button: opens the palette (same as Ctrl/⌘ K). */
export function PaletteButton() {
  return (
    <button
      type="button"
      onClick={() => window.dispatchEvent(new Event("open-command-palette"))}
      className="hidden h-8 w-44 cursor-pointer items-center gap-2 rounded-md border border-border/80 bg-surface/80 px-2.5 text-xs text-muted shadow-2xs transition-colors hover:border-border hover:bg-surface hover:text-text md:flex lg:w-52"
      title="Search and commands (Ctrl/⌘ K)"
    >
      <Search className="size-3.5 shrink-0" aria-hidden />
      <span>Search</span>
      <kbd
        aria-hidden
        className="ml-auto rounded border border-border/80 bg-surface-2 px-1.5 py-px font-mono text-[10px]"
      >
        ⌘K
      </kbd>
    </button>
  );
}
