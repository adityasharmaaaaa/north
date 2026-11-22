"use client";

import { Bot, Maximize2, MessageSquarePlus } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/dialog";

import { Chat } from "./chat";

interface PanelState {
  open: (question?: string) => void;
}

const PanelContext = createContext<PanelState | null>(null);

/** Opens the assistant from anywhere (the dashboard's quick add uses it). */
export function useAssistantPanel(): PanelState {
  return useContext(PanelContext) ?? { open: () => {} };
}

/** Is this key press the panel shortcut (Ctrl+J, or ⌘J on a Mac)? */
export function isPanelShortcut(e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey">) {
  return (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "j";
}

/** The assistant as a slide-over on every page, toggled with Ctrl/⌘ J. It keeps the last
 * conversation until you start a new one. Hidden on /assistant itself. */
export function AssistantPanelProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [conversation, setConversation] = useState<string | null>(null);
  const [seed, setSeed] = useState(0);
  const [question, setQuestion] = useState<string | undefined>();
  const onPage = pathname?.startsWith("/assistant");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isPanelShortcut(e) && !onPage) {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onPage]);

  const openPanel = useCallback((q?: string) => {
    if (q) {
      // A question from elsewhere starts a fresh chat with it.
      setConversation(null);
      setQuestion(q);
      setSeed((s) => s + 1);
    }
    setOpen(true);
  }, []);
  const value = useMemo(() => ({ open: openPanel }), [openPanel]);

  return (
    <PanelContext.Provider value={value}>
      {children}
      <Sheet
        open={open && !onPage}
        onOpenChange={setOpen}
        title="Assistant"
        headerAction={
          <>
            <Button
              variant="ghost"
              size="icon"
              aria-label="New chat"
              onClick={() => {
                setConversation(null);
                setQuestion(undefined);
                setSeed((s) => s + 1);
              }}
            >
              <MessageSquarePlus className="size-4" />
            </Button>
            <Link
              href={conversation ? `/assistant?c=${conversation}` : "/assistant"}
              onClick={() => setOpen(false)}
              aria-label="Open full page"
              className="rounded-md p-2 text-muted hover:bg-surface-2 hover:text-text"
            >
              <Maximize2 className="size-4" />
            </Link>
          </>
        }
      >
        <Chat
          key={seed}
          conversationId={conversation}
          onConversation={setConversation}
          initialQuestion={question}
          compact
        />
      </Sheet>
    </PanelContext.Provider>
  );
}

export function AssistantButton() {
  const { open } = useAssistantPanel();
  const pathname = usePathname();
  if (pathname?.startsWith("/assistant")) return null;
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label="Open assistant (Ctrl+J)"
      title="Assistant (Ctrl/⌘ J)"
      onClick={() => open()}
    >
      <Bot className="size-4" />
    </Button>
  );
}
