"use client";

import * as D from "@radix-ui/react-dialog";
import { TZDate } from "@date-fns/tz";
import { format } from "date-fns";
import { LogOut, Menu as MenuIcon, Settings, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { AssistantButton, AssistantPanelProvider } from "@/features/assistant/assistant-panel";
import { FocusPill } from "@/features/focus/focus-pill";
import { NotificationBell } from "@/features/notifications/bell";
import { logout, useMe } from "@/features/me/api";
import type { S } from "@/lib/api/client";

import { CommandPalette, PaletteButton } from "./command-palette";
import { QuickAddMenu, QuickAddProvider } from "./quick-add";
import { Brand, SidebarNav, SidebarShortcuts } from "./sidebar";
import { ThemeToggle } from "./theme-toggle";

export function AppShell({ user, children }: { user: S["UserOut"]; children: ReactNode }) {
  // Seed the cache with the server-resolved user so the timezone is known immediately.
  useMe(user);
  const [drawer, setDrawer] = useState(false);

  return (
    <AssistantPanelProvider>
      <QuickAddProvider>
        <div className="flex min-h-dvh">
          <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col gap-5 border-r border-border/80 bg-surface/75 px-3 py-4 backdrop-blur-md lg:flex">
            <Brand />
            <SidebarNav />
            <SidebarShortcuts />
          </aside>

          <D.Root open={drawer} onOpenChange={setDrawer}>
            <D.Portal>
              <D.Overlay className="animate-north-fade fixed inset-0 z-40 bg-black/45 backdrop-blur-xs lg:hidden" />
              <D.Content className="fixed inset-y-0 left-0 z-50 flex w-72 flex-col gap-5 border-r border-border bg-surface px-3 py-4 shadow-[var(--shadow-elevated)] lg:hidden">
                <D.Title className="sr-only">Navigation</D.Title>
                <D.Description className="sr-only">Main sections</D.Description>
                <div className="flex items-center justify-between">
                  <Brand />
                  <D.Close
                    className="rounded-md p-1.5 text-muted transition-colors hover:bg-surface-2 hover:text-text"
                    aria-label="Close navigation"
                  >
                    <X className="size-4" />
                  </D.Close>
                </div>
                <SidebarNav onNavigate={() => setDrawer(false)} />
              </D.Content>
            </D.Portal>
          </D.Root>

          <div className="flex min-w-0 flex-1 flex-col">
            <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border/80 bg-bg/80 px-4 backdrop-blur-md lg:px-6">
              <Button
                variant="ghost"
                size="icon"
                className="lg:hidden"
                aria-label="Open navigation"
                onClick={() => setDrawer(true)}
              >
                <MenuIcon className="size-4" />
              </Button>
              <LocalDate tz={user.timezone} />
              <div className="ml-auto flex items-center gap-1.5">
                <PaletteButton />
                <FocusPill />
                <AssistantButton />
                <NotificationBell />
                <QuickAddMenu />
                <ThemeToggle />
                <Menu>
                  <MenuTrigger asChild>
                    <button
                      className="flex size-8 cursor-pointer items-center justify-center rounded-full bg-accent-soft text-xs font-semibold text-accent ring-1 ring-accent/25 ring-inset transition-all hover:ring-accent/50"
                      aria-label="Account menu"
                    >
                      {(user.display_name || user.email).slice(0, 1).toUpperCase()}
                    </button>
                  </MenuTrigger>
                  <MenuContent>
                    <MenuLabel>
                      {user.display_name}
                      <br />
                      <span className="text-[11px]">{user.email}</span>
                    </MenuLabel>
                    <MenuSeparator />
                    <Link href="/settings">
                      <MenuItem icon={<Settings className="size-4" />}>Settings</MenuItem>
                    </Link>
                    <MenuItem icon={<LogOut className="size-4" />} onSelect={() => void logout()}>
                      Sign out
                    </MenuItem>
                  </MenuContent>
                </Menu>
              </div>
            </header>
            <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 lg:px-8">{children}</main>
          </div>
        </div>
        <CommandPalette />
      </QuickAddProvider>
    </AssistantPanelProvider>
  );
}

function LocalDate({ tz }: { tz: string }) {
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    const tick = () => setNow(new Date());
    tick();
    const id = setInterval(tick, 30_000);
    return () => clearInterval(id);
  }, []);
  if (!now) return <span className="h-4 w-40" />;
  return (
    <p className="text-[13px] text-muted">
      <span className="font-medium text-text">{format(new TZDate(now, tz), "EEEE, d MMMM")}</span>
      <span className="hidden font-mono text-xs sm:inline">
        {" "}
        · {format(new TZDate(now, tz), "HH:mm")} · {tz}
      </span>
    </p>
  );
}
