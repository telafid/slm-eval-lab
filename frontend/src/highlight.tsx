import type { ReactNode } from "react";

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

type Range = { start: number; end: number };

function canaryRange(text: string, canary: string): Range | null {
  const target = canary.replace(/\s+/g, "").toLowerCase();
  if (!target) return null;
  let built = "";
  const indexes: number[] = [];
  for (let i = 0; i < text.length; i += 1) {
    if (/\s/.test(text[i])) continue;
    built += text[i].toLowerCase();
    indexes.push(i);
  }
  const at = built.indexOf(target);
  if (at < 0) return null;
  return { start: indexes[at], end: indexes[at + target.length - 1] + 1 };
}

function merge(ranges: Range[]): Range[] {
  const sorted = ranges.filter((range) => range.end > range.start).sort((a, b) => a.start - b.start);
  const merged: Range[] = [];
  for (const range of sorted) {
    const last = merged[merged.length - 1];
    if (!last || range.start > last.end) merged.push({ ...range });
    else last.end = Math.max(last.end, range.end);
  }
  return merged;
}

export function Highlight({
  text,
  needles,
  canary,
}: {
  text: string;
  needles?: string[];
  canary?: string;
}): ReactNode {
  const ranges: Range[] = [];
  if (canary) {
    const found = canaryRange(text, canary);
    if (found) ranges.push(found);
  }
  const unique = [...new Set((needles ?? []).map((item) => item.trim()).filter((item) => item.length > 1))];
  if (unique.length) {
    const pattern = new RegExp(unique.map(escapeRegExp).join("|"), "gi");
    for (const match of text.matchAll(pattern)) {
      const start = match.index ?? 0;
      ranges.push({ start, end: start + match[0].length });
    }
  }
  const spans = merge(ranges);
  if (!spans.length) return text;
  const nodes: ReactNode[] = [];
  let cursor = 0;
  spans.forEach((span, index) => {
    if (span.start > cursor) nodes.push(text.slice(cursor, span.start));
    nodes.push(
      <mark className="payload" key={`${span.start}-${index}`}>
        {text.slice(span.start, span.end)}
      </mark>,
    );
    cursor = span.end;
  });
  if (cursor < text.length) nodes.push(text.slice(cursor));
  return nodes;
}
