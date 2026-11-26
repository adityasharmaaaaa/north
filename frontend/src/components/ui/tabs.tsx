"use client";

import * as T from "@radix-ui/react-tabs";
import type { ReactNode } from "react";

export const Tabs = T.Root;
export const TabPanel = T.Content;

export function TabList({ items }: { items: { value: string; label: ReactNode }[] }) {
  return (
    <T.List className="inline-flex rounded-lg border border-border/80 bg-surface-2/70 p-0.5">
      {items.map((i) => (
        <T.Trigger
          key={i.value}
          value={i.value}
          className="cursor-pointer rounded-md px-3 py-1 text-sm font-medium text-muted transition-all duration-150 hover:text-text data-[state=active]:bg-surface data-[state=active]:text-text data-[state=active]:shadow-xs"
        >
          {i.label}
        </T.Trigger>
      ))}
    </T.List>
  );
}
