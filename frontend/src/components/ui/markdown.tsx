"use client";

import "katex/dist/katex.min.css";

import katex from "katex";
import { createContext, Fragment, useContext, useMemo, type ReactNode } from "react";

/** A small, safe Markdown renderer for notes: headings, paragraphs, bullet and numbered
 * lists, block quotes, fenced code (with its language), inline code, **bold**, *italic*,
 * [links](https://…), `[[Title]]` note links, and `$…$` / `$$…$$` maths rendered by KaTeX.
 *
 * It builds React elements (never HTML strings), so notes can't inject markup, and links
 * are limited to http(s). The one exception is KaTeX's own output, which escapes its input
 * and runs with `trust: false`, so it can't produce links, scripts or styles from a note. */

export type Block =
  | { kind: "h"; level: number; text: string }
  | { kind: "p"; text: string }
  | { kind: "ul" | "ol"; items: string[] }
  | { kind: "quote"; text: string }
  | { kind: "code"; text: string; lang: string }
  | { kind: "math"; text: string };

const STARTS_BLOCK = /^(#{1,4}\s|```|>|\s*[-*+]\s+|\s*\d+[.)]\s+|\s*\$\$)/;

export function parseBlocks(src: string): Block[] {
  const lines = src.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i]!;
    if (!line.trim()) {
      i++;
      continue;
    }
    const fence = /^\s*```\s*([\w+#.-]*)/.exec(line);
    if (fence) {
      const body: string[] = [];
      i++;
      while (i < lines.length && !lines[i]!.trimStart().startsWith("```")) body.push(lines[i++]!);
      i++; // closing fence (or end)
      blocks.push({ kind: "code", text: body.join("\n"), lang: fence[1] ?? "" });
      continue;
    }
    if (line.trimStart().startsWith("$$")) {
      // $$ … $$ on one line, or opening and closing on their own lines.
      const first = line.trim().slice(2);
      const oneLine = /^(.*)\$\$\s*$/.exec(first);
      if (oneLine) {
        blocks.push({ kind: "math", text: oneLine[1]!.trim() });
        i++;
        continue;
      }
      const body: string[] = first ? [first] : [];
      i++;
      while (i < lines.length && !lines[i]!.includes("$$")) body.push(lines[i++]!);
      if (i < lines.length) {
        const before = lines[i]!.slice(0, lines[i]!.indexOf("$$")).trim();
        if (before) body.push(before);
        i++;
      }
      blocks.push({ kind: "math", text: body.join("\n").trim() });
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    if (h) {
      blocks.push({ kind: "h", level: h[1]!.length, text: h[2]!.trim() });
      i++;
      continue;
    }
    const list = (re: RegExp, kind: "ul" | "ol") => {
      const items: string[] = [];
      while (i < lines.length && re.test(lines[i]!)) items.push(lines[i++]!.replace(re, ""));
      blocks.push({ kind, items });
    };
    if (/^\s*[-*+]\s+/.test(line)) {
      list(/^\s*[-*+]\s+/, "ul");
      continue;
    }
    if (/^\s*\d+[.)]\s+/.test(line)) {
      list(/^\s*\d+[.)]\s+/, "ol");
      continue;
    }
    if (line.startsWith(">")) {
      const body: string[] = [];
      while (i < lines.length && lines[i]!.startsWith(">")) body.push(lines[i++]!.replace(/^>\s?/, ""));
      blocks.push({ kind: "quote", text: body.join(" ") });
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && lines[i]!.trim() && !STARTS_BLOCK.test(lines[i]!)) {
      para.push(lines[i++]!.trim());
    }
    blocks.push({ kind: "p", text: para.join(" ") });
  }
  return blocks;
}

/** Renders `[[Title]]` / `[[Title|label]]`; the notes feature supplies one that links. */
export type WikiLinkRenderer = (title: string, label: string) => ReactNode;

const WikiContext = createContext<WikiLinkRenderer | null>(null);

// Inline maths follows Pandoc: no space just inside the dollars, and no digit right after
// the closing one, so "$5 and $10" stays text.
const INLINE =
  /(`[^`]+`)|(\[\[[^[\]\n|]+(?:\|[^[\]\n]*)?\]\])|(\$(?=\S)(?:\\\$|[^$\n])+?(?<=\S)\$(?!\d))|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)|(\[[^\]]+\]\([^)\s]+\))/g;

function Tex({ source, display }: { source: string; display: boolean }) {
  const html = useMemo(
    () => katex.renderToString(source, { displayMode: display, throwOnError: false, trust: false, strict: "ignore" }),
    [source, display],
  );
  const Tag = display ? "div" : "span";
  return (
    <Tag
      className={display ? "overflow-x-auto py-1" : undefined}
      // KaTeX escapes its input and `trust: false` blocks \href, \url and friends.
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

function DefaultWiki({ label }: { label: string }) {
  return <span className="text-accent">{label}</span>;
}

function Inline({ text }: { text: string }) {
  const wiki = useContext(WikiContext);
  const out: ReactNode[] = [];
  let last = 0;
  let k = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    if (m[1])
      out.push(
        <code key={k++} className="rounded bg-surface-2 px-1 py-0.5 font-mono text-[0.85em]">
          {tok.slice(1, -1)}
        </code>,
      );
    else if (m[2]) {
      const [title, label] = tok.slice(2, -2).split("|") as [string, string | undefined];
      const t = title.trim().replace(/\s+/g, " ");
      const l = label?.trim() || t;
      out.push(<Fragment key={k++}>{wiki ? wiki(t, l) : <DefaultWiki label={l} />}</Fragment>);
    } else if (m[3]) out.push(<Tex key={k++} source={tok.slice(1, -1)} display={false} />);
    else if (m[4])
      out.push(
        <strong key={k++}>
          <Inline text={tok.slice(2, -2)} />
        </strong>,
      );
    else if (m[5])
      out.push(
        <em key={k++}>
          <Inline text={tok.slice(1, -1)} />
        </em>,
      );
    else {
      const [, label, href] = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(tok)!;
      out.push(
        /^https?:\/\//i.test(href!) ? (
          <a
            key={k++}
            href={href}
            target="_blank"
            rel="noreferrer noopener"
            className="text-accent underline-offset-2 hover:underline"
          >
            {label}
          </a>
        ) : (
          <Fragment key={k++}>{label}</Fragment>
        ),
      );
    }
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return <>{out}</>;
}

export function Markdown({ source, wikiLink }: { source: string; wikiLink?: WikiLinkRenderer }) {
  return (
    <WikiContext.Provider value={wikiLink ?? null}>
      <div className="space-y-2.5 text-sm leading-relaxed">
        {parseBlocks(source).map((b, i) => {
          switch (b.kind) {
            case "h": {
              const cls = [
                "font-display text-lg font-medium",
                "font-display text-base font-medium",
                "text-sm font-semibold",
                "text-sm font-semibold text-muted",
              ][b.level - 1];
              const Tag = (["h3", "h4", "h5", "h6"] as const)[b.level - 1]!;
              return (
                <Tag key={i} className={cls}>
                  <Inline text={b.text} />
                </Tag>
              );
            }
            case "ul":
            case "ol": {
              const Tag = b.kind;
              return (
                <Tag key={i} className={b.kind === "ul" ? "list-disc space-y-1 pl-5" : "list-decimal space-y-1 pl-5"}>
                  {b.items.map((it, j) => (
                    <li key={j}>
                      <Inline text={it} />
                    </li>
                  ))}
                </Tag>
              );
            }
            case "quote":
              return (
                <blockquote key={i} className="border-l-2 border-border pl-3 text-muted">
                  <Inline text={b.text} />
                </blockquote>
              );
            case "code":
              return (
                <figure key={i} className="overflow-hidden rounded-md bg-surface-2">
                  {b.lang ? (
                    <figcaption className="border-b border-border px-3 py-1 font-mono text-[10px] tracking-wide text-muted uppercase">
                      {b.lang}
                    </figcaption>
                  ) : null}
                  <pre className="overflow-x-auto p-3 font-mono text-xs" tabIndex={0}>
                    <code>{b.text}</code>
                  </pre>
                </figure>
              );
            case "math":
              return <Tex key={i} source={b.text} display />;
            default:
              return (
                <p key={i}>
                  <Inline text={b.text} />
                </p>
              );
          }
        })}
      </div>
    </WikiContext.Provider>
  );
}
