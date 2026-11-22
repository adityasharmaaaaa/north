"use client";

import { forwardRef, useId, useImperativeHandle, useRef, useState, type KeyboardEvent } from "react";

import { Textarea } from "@/components/ui/input";
import { cn } from "@/lib/utils";

import { useNoteTitles } from "./api";
import { insertLink, linkQueryAt } from "./text";

/** A markdown textarea that suggests note titles after `[[` (arrow keys, Enter or Tab to
 * pick, Escape to dismiss). It is an ARIA combobox over the textarea. */
export const LinkTextarea = forwardRef<
  HTMLTextAreaElement,
  {
    id: string;
    value: string;
    onChange: (value: string) => void;
    excludeId?: string;
    className?: string;
    placeholder?: string;
    "aria-label"?: string;
    onKeyDown?: (e: KeyboardEvent<HTMLTextAreaElement>) => void;
  }
>(function LinkTextarea({ id, value, onChange, excludeId, className, onKeyDown, ...rest }, ref) {
  const inner = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => inner.current!);
  const [query, setQuery] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const listId = useId();
  const titles = useNoteTitles(query);
  const options = (titles.data ?? []).filter((t) => t.id !== excludeId);
  const open = query !== null && options.length > 0;

  const sync = (text: string, caret: number) => {
    const q = linkQueryAt(text, caret);
    setQuery(q);
    if (q !== query) setActive(0);
  };

  const pick = (title: string) => {
    const el = inner.current;
    if (!el) return;
    const next = insertLink(value, el.selectionStart, title);
    onChange(next.text);
    setQuery(null);
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(next.caret, next.caret);
    });
  };

  return (
    <div className="relative">
      <Textarea
        ref={inner}
        id={id}
        value={value}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open ? `${listId}-${active}` : undefined}
        className={cn("font-mono text-[13px] leading-relaxed", className)}
        onChange={(e) => {
          onChange(e.target.value);
          sync(e.target.value, e.target.selectionStart);
        }}
        onClick={(e) => sync(value, e.currentTarget.selectionStart)}
        onBlur={() => setTimeout(() => setQuery(null), 120)}
        onKeyDown={(e) => {
          if (open) {
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              const d = e.key === "ArrowDown" ? 1 : -1;
              setActive((a) => (a + d + options.length) % options.length);
              return;
            }
            if (e.key === "Enter" || e.key === "Tab") {
              e.preventDefault();
              pick(options[active]!.title);
              return;
            }
            if (e.key === "Escape") {
              e.preventDefault();
              setQuery(null);
              return;
            }
          }
          onKeyDown?.(e);
        }}
        {...rest}
      />
      <ul
        id={listId}
        role="listbox"
        aria-label="Link to note"
        hidden={!open}
        className="absolute top-full left-0 z-20 mt-1 max-h-60 w-72 overflow-y-auto rounded-md border border-border bg-surface p-1 shadow-lg"
      >
        {options.map((o, i) => (
          <li
            key={o.id}
            id={`${listId}-${i}`}
            role="option"
            aria-selected={i === active}
            onMouseDown={(e) => {
              e.preventDefault();
              pick(o.title);
            }}
            className="cursor-pointer truncate rounded px-2 py-1.5 text-sm aria-selected:bg-surface-2"
          >
            {o.title}
          </li>
        ))}
      </ul>
    </div>
  );
});
