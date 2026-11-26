"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

import { NAV, type NavGroup, type NavItem } from "./nav";

const GROUPS: NavGroup[] = ["Plan", "Execute", "Reflect", "Life", "System"];

export function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const byGroup = new Map<NavGroup, NavItem[]>();
  for (const item of NAV) {
    const list = byGroup.get(item.group) ?? [];
    list.push(item);
    byGroup.set(item.group, list);
  }

  return (
    <nav aria-label="Main" className="flex flex-1 flex-col gap-4 overflow-y-auto pr-0.5">
      {GROUPS.map((group) => {
        const items = byGroup.get(group);
        if (!items?.length) return null;
        return (
          <div key={group} className="space-y-0.5">
            <p className="px-2.5 pb-1 text-[10px] font-semibold tracking-wider text-muted/75 uppercase">{group}</p>
            {items.map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              if (item.phase) {
                return (
                  <span
                    key={item.href}
                    aria-disabled="true"
                    title={`Arrives in Phase ${item.phase}`}
                    className="flex cursor-not-allowed items-center gap-2.5 rounded-md px-2.5 py-1.5 text-sm text-muted/60"
                  >
                    <Icon className="size-4 shrink-0" aria-hidden />
                    <span className="flex-1 truncate">{item.label}</span>
                    <span className="rounded bg-surface-2 px-1.5 text-[10px] font-medium text-muted">
                      P{item.phase}
                    </span>
                  </span>
                );
              }
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={onNavigate}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "group relative flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13.5px] transition-all duration-150",
                    active
                      ? "bg-accent-soft/85 font-medium text-accent shadow-2xs"
                      : "text-muted hover:bg-surface-2/75 hover:text-text",
                  )}
                >
                  {active ? (
                    <span className="absolute top-1.5 bottom-1.5 left-0.5 w-0.5 rounded-full bg-accent" aria-hidden />
                  ) : null}
                  <Icon
                    className={cn(
                      "size-4 shrink-0 transition-colors",
                      active ? "text-accent" : "text-muted/85 group-hover:text-text",
                    )}
                    aria-hidden
                  />
                  <span className="truncate">{item.label}</span>
                </Link>
              );
            })}
          </div>
        );
      })}
    </nav>
  );
}

/** Geometric four-point North Star emblem used in the sidebar and auth stage. */
export function NorthMark({ className = "size-7" }: { className?: string }) {
  return (
    <span
      className={cn(
        "flex shrink-0 items-center justify-center rounded-lg bg-accent text-accent-fg shadow-xs ring-1 ring-inset ring-white/15",
        className,
      )}
      aria-hidden
    >
      <svg viewBox="0 0 24 24" className="size-[58%]" fill="none">
        <path d="M12 2L14.4 9.6L22 12L14.4 14.4L12 22L9.6 14.4L2 12L9.6 9.6L12 2Z" fill="currentColor" />
        <circle cx="12" cy="12" r="1.75" className="fill-accent" />
      </svg>
    </span>
  );
}

export function Brand() {
  return (
    <Link href="/dashboard" className="group flex items-center gap-2.5 px-2">
      <NorthMark className="size-7 transition-transform duration-200 group-hover:scale-105" />
      <span className="font-display text-lg font-medium tracking-tight text-text">North</span>
      <span className="rounded border border-border/80 bg-surface-2 px-1.5 py-px font-mono text-[10px] font-medium text-muted">
        OS
      </span>
    </Link>
  );
}

export function SidebarShortcuts() {
  return (
    <div className="mt-auto border-t border-border/70 pt-3">
      <button
        type="button"
        onClick={() => window.dispatchEvent(new Event("open-command-palette"))}
        className="flex w-full cursor-pointer items-center justify-between rounded-md border border-border/70 bg-bg/60 px-2.5 py-2 text-xs text-muted transition-colors hover:border-border hover:bg-surface-2/80 hover:text-text"
      >
        <span>Quick command</span>
        <kbd className="rounded border border-border bg-surface px-1.5 py-0.5 font-mono text-[10px] text-muted">⌘K</kbd>
      </button>
    </div>
  );
}
