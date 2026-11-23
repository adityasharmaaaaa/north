"use client";

import { Bell } from "lucide-react";
import { useRouter } from "next/navigation";

import { Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { fmtRelative } from "@/lib/time";
import { cn } from "@/lib/utils";

import { useNotificationMutations, useNotifications } from "./api";

/** The header bell: unread count, the latest notifications, and mark-as-read. */
export function NotificationBell() {
  const router = useRouter();
  const list = useNotifications();
  const { read, readAll } = useNotificationMutations();
  const unread = list.data?.unread ?? 0;
  const items = list.data?.items ?? [];

  return (
    // Not modal: the rest of the page stays reachable (and isn't aria-hidden while open).
    <Menu modal={false}>
      <MenuTrigger asChild>
        <button
          type="button"
          aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
          className="relative flex size-9 items-center justify-center rounded-md text-muted hover:bg-surface-2 hover:text-text"
        >
          <Bell className="size-4" aria-hidden />
          {unread ? (
            <span className="absolute top-1 right-1 min-w-4 rounded-full bg-accent px-1 text-center text-[10px] leading-4 font-semibold text-accent-fg tabular-nums">
              {unread > 9 ? "9+" : unread}
            </span>
          ) : null}
        </button>
      </MenuTrigger>
      <MenuContent>
        <div className="w-80">
          <div className="flex items-center justify-between">
            <MenuLabel>Notifications</MenuLabel>
            {unread ? (
              <button
                type="button"
                className="px-2 text-xs text-accent hover:underline"
                onClick={() => readAll.mutate()}
              >
                Mark all read
              </button>
            ) : null}
          </div>
          <MenuSeparator />
          {items.length ? (
            <div className="max-h-96 overflow-y-auto">
              {items.slice(0, 12).map((n) => (
                <MenuItem
                  key={n.id}
                  onSelect={() => {
                    if (!n.read_at) read.mutate(n.id);
                    if (n.link) router.push(n.link);
                  }}
                >
                  <span className="flex min-w-0 flex-col gap-0.5">
                    <span className={cn("flex items-center gap-1.5 text-sm", !n.read_at && "font-medium text-text")}>
                      {!n.read_at ? (
                        <span className="size-1.5 shrink-0 rounded-full bg-accent" aria-label="Unread" />
                      ) : null}
                      {n.urgency === "urgent" ? <span className="text-danger">Urgent · </span> : null}
                      <span className="truncate">{n.title}</span>
                    </span>
                    <span className="text-[11px] text-muted">{fmtRelative(n.created_at)}</span>
                  </span>
                </MenuItem>
              ))}
            </div>
          ) : (
            <p className="px-3 py-4 text-center text-xs text-muted">
              Nothing yet. Reminders for sessions, deadlines and bills show here.
            </p>
          )}
        </div>
      </MenuContent>
    </Menu>
  );
}
