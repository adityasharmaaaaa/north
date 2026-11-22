import { Fragment, type ReactNode } from "react";

/** A small, safe Markdown renderer for topic notes: headings, paragraphs, bullet and numbered
 * lists, block quotes, fenced code, inline code, **bold**, *italic* and [links](https://…).
 * It builds React elements (never HTML strings), so notes can't inject markup, and links are
 * limited to http(s). */

type Block =
  | { kind: "h"; level: number; text: string }
  | { kind: "p"; text: string }
  | { kind: "ul" | "ol"; items: string[] }
  | { kind: "quote"; text: string }
  | { kind: "code"; text: string };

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
    if (line.trimStart().startsWith("```")) {
      const body: string[] = [];
      i++;
      while (i < lines.length && !lines[i]!.trimStart().startsWith("```")) body.push(lines[i++]!);
      i++; // closing fence (or end)
      blocks.push({ kind: "code", text: body.join("\n") });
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
    while (i < lines.length && lines[i]!.trim() && !/^(#{1,4}\s|```|>|\s*[-*+]\s+|\s*\d+[.)]\s+)/.test(lines[i]!)) {
      para.push(lines[i++]!.trim());
    }
    blocks.push({ kind: "p", text: para.join(" ") });
  }
  return blocks;
}

const INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)|(\[[^\]]+\]\([^)\s]+\))/g;

export function renderInline(text: string): ReactNode[] {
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
    else if (m[2]) out.push(<strong key={k++}>{renderInline(tok.slice(2, -2))}</strong>);
    else if (m[3]) out.push(<em key={k++}>{renderInline(tok.slice(1, -1))}</em>);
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
  return out;
}

export function Markdown({ source }: { source: string }) {
  return (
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
                {renderInline(b.text)}
              </Tag>
            );
          }
          case "ul":
          case "ol": {
            const Tag = b.kind;
            return (
              <Tag key={i} className={b.kind === "ul" ? "list-disc space-y-1 pl-5" : "list-decimal space-y-1 pl-5"}>
                {b.items.map((it, j) => (
                  <li key={j}>{renderInline(it)}</li>
                ))}
              </Tag>
            );
          }
          case "quote":
            return (
              <blockquote key={i} className="border-l-2 border-border pl-3 text-muted">
                {renderInline(b.text)}
              </blockquote>
            );
          case "code":
            return (
              <pre key={i} className="overflow-x-auto rounded-md bg-surface-2 p-3 font-mono text-xs">
                <code>{b.text}</code>
              </pre>
            );
          default:
            return <p key={i}>{renderInline(b.text)}</p>;
        }
      })}
    </div>
  );
}
