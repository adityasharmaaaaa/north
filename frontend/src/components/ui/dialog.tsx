"use client";

import * as D from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  className,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children?: ReactNode;
  footer?: ReactNode;
  className?: string;
}) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="animate-north-fade fixed inset-0 z-40 bg-black/45 backdrop-blur-xs" />
        <D.Content
          className={cn(
            "animate-north-dialog fixed top-1/2 left-1/2 z-50 flex max-h-[90vh] w-[calc(100vw-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 flex-col rounded-lg border border-border bg-surface shadow-[var(--shadow-elevated)] focus:outline-none dark:ring-1 dark:ring-inset dark:ring-white/[0.06]",
            className,
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b border-border/80 px-5 py-4">
            <div>
              <D.Title className="font-display text-lg leading-snug font-medium tracking-tight">{title}</D.Title>
              {description ? (
                <D.Description className="mt-0.5 text-sm text-muted">{description}</D.Description>
              ) : (
                <D.Description className="sr-only">{title}</D.Description>
              )}
            </div>
            <D.Close
              className="rounded-md p-1.5 text-muted transition-colors hover:bg-surface-2 hover:text-text"
              aria-label="Close"
            >
              <X className="size-4" />
            </D.Close>
          </div>
          <div className="overflow-y-auto px-5 py-4">{children}</div>
          {footer ? (
            <div className="flex justify-end gap-2 border-t border-border/80 bg-surface-2/35 px-5 py-3">{footer}</div>
          ) : null}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

/** A panel that slides in from the right (detail views). */
export function Sheet({
  open,
  onOpenChange,
  title,
  children,
  headerAction,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  children?: ReactNode;
  headerAction?: ReactNode;
}) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="animate-north-fade fixed inset-0 z-40 bg-black/35 backdrop-blur-[2px]" />
        <D.Content className="animate-north-sheet fixed inset-y-0 right-0 z-50 flex w-full max-w-xl flex-col border-l border-border bg-surface shadow-[var(--shadow-elevated)] focus:outline-none">
          <div className="flex items-center justify-between gap-3 border-b border-border/80 px-5 py-3.5">
            <D.Title className="truncate font-display text-base font-medium tracking-tight">{title}</D.Title>
            <D.Description className="sr-only">{title}</D.Description>
            <div className="flex items-center gap-1">
              {headerAction}
              <D.Close
                className="rounded-md p-1.5 text-muted transition-colors hover:bg-surface-2 hover:text-text"
                aria-label="Close"
              >
                <X className="size-4" />
              </D.Close>
            </div>
          </div>
          <div className="flex-1 overflow-y-auto">{children}</div>
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}
