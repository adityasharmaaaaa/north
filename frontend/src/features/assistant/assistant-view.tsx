"use client";

import { MessageSquarePlus, MoreHorizontal, Pin } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/feedback";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { errorMessage } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";
import { cn } from "@/lib/utils";

import { useConversationMutations, useConversations, type Conversation } from "./api";
import { Chat } from "./chat";

/** /assistant: kept conversations beside the chat. The open one is in the URL (?c=). */
export function AssistantView() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const selected = params.get("c");
  const [archived, setArchived] = useState(false);
  // Remount the chat only when you pick or start one, not when its first question creates it.
  const [chatKey, setChatKey] = useState(0);
  const list = useConversations(archived);
  const show = (id: string | null) => router.replace(id ? `${pathname}?c=${id}` : pathname, { scroll: false });
  const open = (id: string | null) => {
    setChatKey((k) => k + 1);
    show(id);
  };

  return (
    <div className="flex h-[calc(100dvh-8rem)] flex-col">
      <PageHeader
        title="Assistant"
        description="Ask about your goals, schedule, study, habits, notes and money. Press Ctrl/⌘ J anywhere."
        actions={
          <Button onClick={() => open(null)} variant="secondary">
            <MessageSquarePlus className="size-4" /> New chat
          </Button>
        }
      />
      <div className="grid min-h-0 flex-1 gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]">
        <nav aria-label="Conversations" className="hidden min-h-0 flex-col gap-2 lg:flex">
          <div className="flex gap-1 text-xs">
            {[false, true].map((a) => (
              <button
                key={String(a)}
                type="button"
                aria-pressed={archived === a}
                onClick={() => setArchived(a)}
                className={cn(
                  "rounded-md px-2 py-1 text-muted hover:bg-surface-2",
                  archived === a && "bg-surface-2 text-text",
                )}
              >
                {a ? "Archived" : "Recent"}
              </button>
            ))}
          </div>
          <ul className="min-h-0 flex-1 space-y-0.5 overflow-y-auto">
            {list.data?.map((c) => (
              <ConversationItem
                key={c.id}
                conversation={c}
                active={c.id === selected}
                onOpen={() => open(c.id)}
                onGone={() => c.id === selected && open(null)}
              />
            ))}
            {list.data && !list.data.length ? (
              <li className="px-2 py-1 text-xs text-muted">{archived ? "Nothing archived." : "No chats yet."}</li>
            ) : null}
          </ul>
        </nav>
        <section aria-label="Chat" className="min-h-0">
          <Chat key={chatKey} conversationId={selected} onConversation={show} />
        </section>
      </div>
    </div>
  );
}

function ConversationItem({
  conversation: c,
  active,
  onOpen,
  onGone,
}: {
  conversation: Conversation;
  active: boolean;
  onOpen: () => void;
  onGone: () => void;
}) {
  const { update, remove } = useConversationMutations();
  const onError = (e: unknown) => toast.error(errorMessage(e));
  return (
    <li className="group flex items-center">
      <button
        type="button"
        onClick={onOpen}
        aria-current={active}
        className={cn(
          "min-w-0 flex-1 rounded-md px-2 py-1.5 text-left text-sm text-muted hover:bg-surface-2 hover:text-text",
          active && "bg-surface-2 font-medium text-text",
        )}
      >
        <span className="flex items-center gap-1.5">
          {c.pinned ? <Pin className="size-3 shrink-0 text-accent" aria-label="Pinned" /> : null}
          <span className="truncate">{c.title}</span>
        </span>
        <span className="block text-[11px] font-normal text-muted">{fmtRelative(c.updated_at)}</span>
      </button>
      <Menu>
        <MenuTrigger
          aria-label={`${c.title} actions`}
          className="rounded p-1 text-muted opacity-60 group-hover:opacity-100 hover:bg-surface-2 focus-visible:opacity-100"
        >
          <MoreHorizontal className="size-3.5" />
        </MenuTrigger>
        <MenuContent>
          <MenuItem
            onSelect={() => {
              const title = prompt("Rename chat", c.title)?.trim();
              if (title && title !== c.title) update.mutate({ id: c.id, title }, { onError });
            }}
          >
            Rename
          </MenuItem>
          <MenuItem onSelect={() => update.mutate({ id: c.id, pinned: !c.pinned }, { onError })}>
            {c.pinned ? "Unpin" : "Pin"}
          </MenuItem>
          <MenuItem
            onSelect={() =>
              update.mutate({ id: c.id, archived: !c.archived }, { onError, onSuccess: () => !c.archived && onGone() })
            }
          >
            {c.archived ? "Restore" : "Archive"}
          </MenuItem>
          <MenuItem
            danger
            onSelect={() => {
              if (confirm(`Delete "${c.title}"?`)) remove.mutate(c.id, { onError, onSuccess: onGone });
            }}
          >
            Delete
          </MenuItem>
        </MenuContent>
      </Menu>
    </li>
  );
}
