"use client";

import * as T from "@radix-ui/react-tabs";
import type { ReactNode } from "react";

export const Tabs = T.Root;
export const TabPanel = T.Content;

export function TabList({ items }: { items: { value: string; label: ReactNode }[] }) {
  return (
    <T.List className="inline-flex rounded-md border border-border bg-surface p-0.5">
      {items.map((i) => (
        <T.Trigger
          key={i.value}
          value={i.value}
          className="rounded px-3 py-1 text-sm text-muted transition-colors data-[state=active]:bg-surface-2 data-[state=active]:text-text data-[state=active]:shadow-xs"
        >
          {i.label}
        </T.Trigger>
      ))}
    </T.List>
  );
}
