import { useState, type ReactNode } from "react";
import { Check, Copy } from "lucide-react";

export interface MarkdownContentProps {
  content: string;
  className?: string;
}

const MAX_INLINE_DEPTH = 12;
const MAX_BLOCK_DEPTH = 8;

type BlockNode =
  | { type: "heading"; level: 1 | 2 | 3 | 4 | 5 | 6; text: string }
  | { type: "code"; language: string; content: string }
  | { type: "paragraph"; lines: string[] }
  | { type: "hr" }
  | { type: "blockquote"; lines: string[] }
  | {
      type: "list";
      ordered: boolean;
      start: number;
      items: ListItemNode[];
    }
  | {
      type: "table";
      headers: string[];
      alignments: Array<"left" | "center" | "right">;
      rows: string[][];
    };

interface ListItemNode {
  contentLines: string[];
  checked?: boolean;
}

/**
 * Validate URLs strictly to prevent XSS via javascript:, data:, vbscript:, etc.
 * Allows only http:, https:, mailto:, and same-document #anchors.
 */
function safeHref(rawUrl: string): string | null {
  const trimmed = rawUrl.trim();
  if (!trimmed) {
    return null;
  }
  if (trimmed.startsWith("#")) {
    return trimmed;
  }
  // Reject protocol-relative URLs (e.g. //evil.com)
  if (trimmed.startsWith("//")) {
    return null;
  }
  // Only allow safe explicit schemes
  try {
    const parsed = new URL(trimmed);
    const protocol = parsed.protocol.toLowerCase();
    if (protocol === "http:" || protocol === "https:" || protocol === "mailto:") {
      return parsed.href;
    }
    return null;
  } catch {
    return null;
  }
}

export function CodeBlock({
  code,
  language,
}: {
  code: string;
  language?: string;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard may be unavailable in restricted contexts.
    }
  };

  return (
    <div className="my-2 overflow-hidden rounded-xl border border-slate-800 bg-slate-950">
      <div className="flex items-center justify-between border-b border-slate-800/80 bg-slate-900/70 px-3 py-1.5 text-[11px] text-slate-400">
        <span className="font-mono uppercase tracking-wider">
          {language || "code"}
        </span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-slate-400 transition hover:bg-slate-800 hover:text-slate-200"
        >
          {copied ? (
            <>
              <Check className="h-3 w-3 text-emerald-400" />
              <span className="text-emerald-400">Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-xs leading-relaxed text-slate-200">
        <code>{code}</code>
      </pre>
    </div>
  );
}

function isHorizontalRule(line: string): boolean {
  return /^\s{0,3}(?:(\*\s*){3,}|(-\s*){3,}|(_\s*){3,})$/.test(line);
}

function parseFenceOpen(
  line: string,
): { char: "`" | "~"; len: number; language: string } | null {
  const match = line.match(/^\s{0,3}(`{3,}|~{3,})([^\n]*)$/);
  if (!match) {
    return null;
  }
  const marker = match[1];
  const info = match[2].trim();
  const char = marker[0] as "`" | "~";
  // Backtick info strings cannot contain backticks (CommonMark)
  if (char === "`" && info.includes("`")) {
    return null;
  }
  const language = info.split(/\s+/)[0] || "text";
  return { char, len: marker.length, language };
}

function isFenceClose(line: string, char: "`" | "~", len: number): boolean {
  const pattern = new RegExp(`^\\s{0,3}${char}{${len},}\\s*$`);
  return pattern.test(line);
}

function parseHeading(
  line: string,
): { level: 1 | 2 | 3 | 4 | 5 | 6; text: string } | null {
  const match = line.match(/^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$/);
  if (!match) {
    return null;
  }
  return {
    level: match[1].length as 1 | 2 | 3 | 4 | 5 | 6,
    text: match[2],
  };
}

function isBlockquoteLine(line: string): boolean {
  return /^\s{0,3}>\s?/.test(line);
}

function stripBlockquotePrefix(line: string): string {
  return line.replace(/^\s{0,3}>\s?/, "");
}

interface ListLineMatch {
  indent: number;
  ordered: boolean;
  start: number;
  markerWidth: number;
  content: string;
}

function matchListItem(line: string): ListLineMatch | null {
  if (isHorizontalRule(line)) {
    return null;
  }
  const unordered = line.match(/^(\s*)([-*+])\s+(.*)$/);
  if (unordered) {
    return {
      indent: unordered[1].replace(/\t/g, "  ").length,
      ordered: false,
      start: 1,
      markerWidth: unordered[1].length + unordered[2].length + 1,
      content: unordered[3],
    };
  }
  const ordered = line.match(/^(\s*)(\d{1,9})([.)])\s+(.*)$/);
  if (ordered) {
    return {
      indent: ordered[1].replace(/\t/g, "  ").length,
      ordered: true,
      start: Number.parseInt(ordered[2], 10) || 1,
      markerWidth: ordered[1].length + ordered[2].length + ordered[3].length + 1,
      content: ordered[4],
    };
  }
  return null;
}

function splitTableRow(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) {
    trimmed = trimmed.slice(1);
  }
  if (trimmed.endsWith("|") && !trimmed.endsWith("\\|")) {
    trimmed = trimmed.slice(0, -1);
  }
  const cells: string[] = [];
  let current = "";
  for (let i = 0; i < trimmed.length; i += 1) {
    const ch = trimmed[i];
    if (ch === "\\" && i + 1 < trimmed.length && trimmed[i + 1] === "|") {
      current += "|";
      i += 1;
    } else if (ch === "|") {
      cells.push(current.trim());
      current = "";
    } else {
      current += ch;
    }
  }
  cells.push(current.trim());
  return cells;
}

function parseTableDelimiter(
  line: string,
): Array<"left" | "center" | "right"> | null {
  if (!line.includes("|") && !line.includes("-")) {
    return null;
  }
  const cells = splitTableRow(line);
  if (cells.length === 0) {
    return null;
  }
  const alignments: Array<"left" | "center" | "right"> = [];
  for (const cell of cells) {
    if (!/^:?-{3,}:?$/.test(cell)) {
      return null;
    }
    const startsColon = cell.startsWith(":");
    const endsColon = cell.endsWith(":");
    if (startsColon && endsColon) {
      alignments.push("center");
    } else if (endsColon) {
      alignments.push("right");
    } else {
      alignments.push("left");
    }
  }
  return alignments;
}

function parseBlocks(raw: string): BlockNode[] {
  const normalized = raw.replace(/\r\n?/g, "\n");
  const lines = normalized.split("\n");
  const blocks: BlockNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    // Skip blank lines
    if (line.trim() === "") {
      i += 1;
      continue;
    }

    // Fenced code block (also handles unclosed fences while streaming)
    const fence = parseFenceOpen(line);
    if (fence) {
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !isFenceClose(lines[i], fence.char, fence.len)) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) {
        i += 1; // skip closing fence
      }
      blocks.push({
        type: "code",
        language: fence.language,
        content: codeLines.join("\n"),
      });
      continue;
    }

    // ATX Heading
    const heading = parseHeading(line);
    if (heading) {
      blocks.push({
        type: "heading",
        level: heading.level,
        text: heading.text,
      });
      i += 1;
      continue;
    }

    // Horizontal rule
    if (isHorizontalRule(line)) {
      blocks.push({ type: "hr" });
      i += 1;
      continue;
    }

    // Blockquote
    if (isBlockquoteLine(line)) {
      const quoteLines: string[] = [];
      while (i < lines.length && isBlockquoteLine(lines[i])) {
        quoteLines.push(stripBlockquotePrefix(lines[i]));
        i += 1;
      }
      blocks.push({ type: "blockquote", lines: quoteLines });
      continue;
    }

    // GFM Table
    if (i + 1 < lines.length && line.includes("|")) {
      const alignments = parseTableDelimiter(lines[i + 1]);
      if (alignments) {
        const headers = splitTableRow(line);
        if (headers.length === alignments.length) {
          i += 2;
          const rows: string[][] = [];
          while (
            i < lines.length &&
            lines[i].trim() !== "" &&
            lines[i].includes("|")
          ) {
            rows.push(splitTableRow(lines[i]));
            i += 1;
          }
          blocks.push({ type: "table", headers, alignments, rows });
          continue;
        }
      }
    }

    // Unordered / Ordered List (handles nested items via indentation)
    const firstList = matchListItem(line);
    if (firstList) {
      const baseIndent = firstList.indent;
      const ordered = firstList.ordered;
      const start = firstList.start;
      const items: ListItemNode[] = [];

      while (i < lines.length) {
        const current = lines[i];

        if (current.trim() === "") {
          // Peek past blank lines to see if the same list continues
          let lookahead = i + 1;
          while (lookahead < lines.length && lines[lookahead].trim() === "") {
            lookahead += 1;
          }
          const nextMatch =
            lookahead < lines.length ? matchListItem(lines[lookahead]) : null;
          if (
            nextMatch &&
            nextMatch.indent === baseIndent &&
            nextMatch.ordered === ordered
          ) {
            i = lookahead;
            continue;
          }
          break;
        }

        const itemMatch = matchListItem(current);
        if (
          itemMatch &&
          itemMatch.indent === baseIndent &&
          itemMatch.ordered === ordered
        ) {
          let itemText = itemMatch.content;
          let checked: boolean | undefined;
          if (!ordered) {
            const taskMatch = itemText.match(/^\[([ xX])\]\s+(.*)$/);
            if (taskMatch) {
              checked = taskMatch[1].toLowerCase() === "x";
              itemText = taskMatch[2];
            }
          }
          items.push({ contentLines: [itemText], checked });
          i += 1;

          // Consume indented continuation lines / nested list items
          while (i < lines.length) {
            const cont = lines[i];
            if (cont.trim() === "") {
              let lookahead = i + 1;
              while (lookahead < lines.length && lines[lookahead].trim() === "") {
                lookahead += 1;
              }
              if (lookahead >= lines.length) {
                break;
              }
              const peek = lines[lookahead];
              const peekIndent = peek.replace(/\t/g, "  ").match(/^\s*/)?.[0].length ?? 0;
              if (peekIndent > baseIndent) {
                items[items.length - 1].contentLines.push("");
                i = lookahead;
                continue;
              }
              break;
            }
            const contMatch = matchListItem(cont);
            if (
              contMatch &&
              contMatch.indent === baseIndent &&
              contMatch.ordered === ordered
            ) {
              break;
            }
            const contIndent = cont.replace(/\t/g, "  ").match(/^\s*/)?.[0].length ?? 0;
            if (contIndent > baseIndent) {
              const stripCount = Math.min(contIndent, baseIndent + 2);
              const normalizedCont = cont.replace(/\t/g, "  ").slice(stripCount);
              items[items.length - 1].contentLines.push(normalizedCont);
              i += 1;
              continue;
            }
            // Non-indented line starting another block ends the list
            break;
          }
          continue;
        }

        break;
      }

      blocks.push({ type: "list", ordered, start, items });
      continue;
    }

    // Paragraph (stops before any block-level starter)
    const paraLines: string[] = [];
    while (i < lines.length) {
      const pLine = lines[i];
      if (pLine.trim() === "") {
        break;
      }
      if (paraLines.length > 0) {
        if (
          parseFenceOpen(pLine) ||
          parseHeading(pLine) ||
          isHorizontalRule(pLine) ||
          isBlockquoteLine(pLine) ||
          matchListItem(pLine)
        ) {
          break;
        }
        if (
          i + 1 < lines.length &&
          pLine.includes("|") &&
          parseTableDelimiter(lines[i + 1])
        ) {
          break;
        }
      }
      paraLines.push(pLine);
      i += 1;
    }
    blocks.push({ type: "paragraph", lines: paraLines });
  }

  return blocks;
}

function isWordChar(ch: string | undefined): boolean {
  if (!ch) {
    return false;
  }
  return /[a-zA-Z0-9_]/.test(ch);
}

/**
 * Find the closing delimiter for emphasis (*, **, ***, _, __, ___, ~~),
 * requiring non-whitespace just before closing and (for underscore) word boundary.
 */
function findClosingDelimiter(
  text: string,
  from: number,
  delimiter: string,
  requireBoundary: boolean,
): number {
  let idx = from;
  while (idx < text.length) {
    const found = text.indexOf(delimiter, idx);
    if (found === -1) {
      return -1;
    }
    if (found > from) {
      const prev = text[found - 1];
      const next = text[found + delimiter.length];
      const notEscaped = prev !== "\\";
      const notSpaceBefore = !/\s/.test(prev);
      const boundaryOk = !requireBoundary || !isWordChar(next);
      // Avoid matching "**" inside "***" when searching for "*"
      const exactAsteriskRun =
        delimiter === "*"
          ? text[found + 1] !== "*" && text[found - 1] !== "*"
          : true;
      const exactUnderscoreRun =
        delimiter === "_"
          ? text[found + 1] !== "_" && text[found - 1] !== "_"
          : true;
      if (
        notEscaped &&
        notSpaceBefore &&
        boundaryOk &&
        exactAsteriskRun &&
        exactUnderscoreRun
      ) {
        return found;
      }
    }
    idx = found + 1;
  }
  return -1;
}

/** Parse `[label](url)` starting at `start` (where `text[start] === "["`). */
function parseLink(
  text: string,
  start: number,
): { label: string; rawUrl: string; end: number } | null {
  let i = start + 1;
  let bracketDepth = 1;
  while (i < text.length && bracketDepth > 0) {
    if (text[i] === "\\" && i + 1 < text.length) {
      i += 2;
      continue;
    }
    if (text[i] === "`") {
      const closeTick = text.indexOf("`", i + 1);
      if (closeTick !== -1) {
        i = closeTick + 1;
        continue;
      }
    }
    if (text[i] === "[") {
      bracketDepth += 1;
    } else if (text[i] === "]") {
      bracketDepth -= 1;
      if (bracketDepth === 0) {
        break;
      }
    }
    i += 1;
  }
  if (bracketDepth !== 0 || text[i + 1] !== "(") {
    return null;
  }
  const label = text.slice(start + 1, i);
  let j = i + 2;
  let parenDepth = 1;
  while (j < text.length && parenDepth > 0) {
    if (text[j] === "\\" && j + 1 < text.length) {
      j += 2;
      continue;
    }
    if (text[j] === "(") {
      parenDepth += 1;
    } else if (text[j] === ")") {
      parenDepth -= 1;
      if (parenDepth === 0) {
        break;
      }
    }
    j += 1;
  }
  if (parenDepth !== 0) {
    return null;
  }
  const rawUrl = text.slice(i + 2, j).trim();
  // Support optional title: (https://example.com "Title")
  const urlPart = rawUrl.split(/\s+/)[0] ?? "";
  return { label, rawUrl: urlPart, end: j + 1 };
}

function renderInline(
  text: string,
  keyPrefix: string,
  depth = 0,
): ReactNode[] {
  if (depth > MAX_INLINE_DEPTH || text.length === 0) {
    return [text];
  }

  const nodes: ReactNode[] = [];
  let buffer = "";
  let i = 0;
  let tokenIdx = 0;

  const flushBuffer = () => {
    if (buffer) {
      nodes.push(buffer);
      buffer = "";
    }
  };

  while (i < text.length) {
    const ch = text[i];

    // Backslash escape for punctuation
    if (ch === "\\" && i + 1 < text.length && /[\\`*_~[\]()#+\-.!|>]/.test(text[i + 1])) {
      buffer += text[i + 1];
      i += 2;
      continue;
    }

    // Inline code span (`code` or ``code``)
    if (ch === "`") {
      let tickLen = 0;
      while (text[i + tickLen] === "`") {
        tickLen += 1;
      }
      const fence = "`".repeat(tickLen);
      let search = i + tickLen;
      let closeIdx = -1;
      while (search < text.length) {
        const candidate = text.indexOf(fence, search);
        if (candidate === -1) {
          break;
        }
        // Ensure exact backtick run length
        if (text[candidate + tickLen] === "`") {
          search = candidate + 1;
          while (text[search] === "`") {
            search += 1;
          }
          continue;
        }
        closeIdx = candidate;
        break;
      }
      if (closeIdx !== -1) {
        flushBuffer();
        let code = text.slice(i + tickLen, closeIdx);
        if (code.length >= 2 && code.startsWith(" ") && code.endsWith(" ")) {
          code = code.slice(1, -1);
        }
        nodes.push(
          <code
            key={`${keyPrefix}-code-${tokenIdx++}`}
            className="rounded border border-slate-700/70 bg-slate-900/90 px-1.5 py-0.5 font-mono text-[0.85em] text-cyan-300"
          >
            {code}
          </code>,
        );
        i = closeIdx + tickLen;
        continue;
      }
    }

    // Link [label](url)
    if (ch === "[") {
      const link = parseLink(text, i);
      if (link) {
        flushBuffer();
        const href = safeHref(link.rawUrl);
        if (href) {
          const isExternal = href.startsWith("http://") || href.startsWith("https://");
          nodes.push(
            <a
              key={`${keyPrefix}-a-${tokenIdx++}`}
              href={href}
              {...(isExternal
                ? { target: "_blank", rel: "noopener noreferrer" }
                : {})}
              className="text-cyan-400 underline decoration-cyan-500/40 underline-offset-2 transition hover:text-cyan-300 hover:decoration-cyan-300"
            >
              {renderInline(link.label, `${keyPrefix}-al-${tokenIdx}`, depth + 1)}
            </a>,
          );
        } else {
          // Unsafe URL scheme (e.g. javascript:): render label as safe plain text
          nodes.push(
            ...renderInline(link.label, `${keyPrefix}-ut-${tokenIdx++}`, depth + 1),
          );
        }
        i = link.end;
        continue;
      }
    }

    // Strikethrough ~~text~~
    if (text.startsWith("~~", i) && !/\s/.test(text[i + 2] ?? " ")) {
      const close = findClosingDelimiter(text, i + 2, "~~", false);
      if (close !== -1) {
        flushBuffer();
        nodes.push(
          <del
            key={`${keyPrefix}-del-${tokenIdx++}`}
            className="text-slate-400 line-through"
          >
            {renderInline(text.slice(i + 2, close), `${keyPrefix}-dt-${tokenIdx}`, depth + 1)}
          </del>,
        );
        i = close + 2;
        continue;
      }
    }

    // Bold + Italic (***text*** or ___text___)
    if (
      (text.startsWith("***", i) ||
        (text.startsWith("___", i) && !isWordChar(text[i - 1]))) &&
      !/\s/.test(text[i + 3] ?? " ")
    ) {
      const delim = text.slice(i, i + 3);
      const close = findClosingDelimiter(text, i + 3, delim, delim === "___");
      if (close !== -1) {
        flushBuffer();
        nodes.push(
          <strong
            key={`${keyPrefix}-bi-${tokenIdx++}`}
            className="font-semibold italic text-slate-100"
          >
            {renderInline(text.slice(i + 3, close), `${keyPrefix}-bit-${tokenIdx}`, depth + 1)}
          </strong>,
        );
        i = close + 3;
        continue;
      }
    }

    // Bold (**text** or __text__)
    if (
      (text.startsWith("**", i) ||
        (text.startsWith("__", i) && !isWordChar(text[i - 1]))) &&
      !/\s/.test(text[i + 2] ?? " ")
    ) {
      const delim = text.slice(i, i + 2);
      const close = findClosingDelimiter(text, i + 2, delim, delim === "__");
      if (close !== -1) {
        flushBuffer();
        nodes.push(
          <strong
            key={`${keyPrefix}-b-${tokenIdx++}`}
            className="font-semibold text-slate-100"
          >
            {renderInline(text.slice(i + 2, close), `${keyPrefix}-bt-${tokenIdx}`, depth + 1)}
          </strong>,
        );
        i = close + 2;
        continue;
      }
    }

    // Italic (*text* or _text_)
    if (
      ((ch === "*" && text[i + 1] !== "*") ||
        (ch === "_" && text[i + 1] !== "_" && !isWordChar(text[i - 1]))) &&
      !/\s/.test(text[i + 1] ?? " ")
    ) {
      const close = findClosingDelimiter(text, i + 1, ch, ch === "_");
      if (close !== -1) {
        flushBuffer();
        nodes.push(
          <em key={`${keyPrefix}-em-${tokenIdx++}`} className="italic text-slate-200">
            {renderInline(text.slice(i + 1, close), `${keyPrefix}-emt-${tokenIdx}`, depth + 1)}
          </em>,
        );
        i = close + 1;
        continue;
      }
    }

    buffer += ch;
    i += 1;
  }

  flushBuffer();
  return nodes;
}

function renderLinesWithBreaks(lines: string[], keyPrefix: string): ReactNode[] {
  const out: ReactNode[] = [];
  lines.forEach((line, idx) => {
    if (idx > 0) {
      out.push(<br key={`${keyPrefix}-br-${idx}`} />);
    }
    out.push(...renderInline(line, `${keyPrefix}-l-${idx}`));
  });
  return out;
}

function renderBlocks(
  blocks: BlockNode[],
  keyPrefix: string,
  depth = 0,
): ReactNode[] {
  if (depth > MAX_BLOCK_DEPTH) {
    return blocks.map((b, idx) => {
      if (b.type === "paragraph") {
        return (
          <p key={`${keyPrefix}-fb-${idx}`} className="whitespace-pre-wrap">
            {b.lines.join("\n")}
          </p>
        );
      }
      return null;
    });
  }

  return blocks.map((block, idx) => {
    const key = `${keyPrefix}-blk-${idx}`;

    switch (block.type) {
      case "code":
        return (
          <CodeBlock key={key} code={block.content} language={block.language} />
        );

      case "heading": {
        const headingStyles: Record<1 | 2 | 3 | 4 | 5 | 6, string> = {
          1: "mt-4 mb-2 border-b border-slate-800/80 pb-1.5 text-lg font-semibold text-slate-100",
          2: "mt-4 mb-1.5 text-base font-semibold text-slate-100",
          3: "mt-3 mb-1 text-sm font-semibold text-slate-100",
          4: "mt-2.5 mb-1 text-sm font-medium text-slate-200",
          5: "mt-2 mb-0.5 text-xs font-semibold uppercase tracking-wide text-slate-300",
          6: "mt-2 mb-0.5 text-xs font-medium uppercase tracking-wide text-slate-400",
        };
        const content = renderInline(block.text, key);
        const cls = headingStyles[block.level];
        if (block.level === 1) return <h1 key={key} className={cls}>{content}</h1>;
        if (block.level === 2) return <h2 key={key} className={cls}>{content}</h2>;
        if (block.level === 3) return <h3 key={key} className={cls}>{content}</h3>;
        if (block.level === 4) return <h4 key={key} className={cls}>{content}</h4>;
        if (block.level === 5) return <h5 key={key} className={cls}>{content}</h5>;
        return <h6 key={key} className={cls}>{content}</h6>;
      }

      case "hr":
        return <hr key={key} className="my-3 border-slate-800" />;

      case "blockquote":
        return (
          <blockquote
            key={key}
            className="my-2 space-y-1.5 border-l-2 border-cyan-500/40 bg-slate-900/40 py-1.5 pl-3 pr-2 text-slate-300"
          >
            {renderBlocks(parseBlocks(block.lines.join("\n")), key, depth + 1)}
          </blockquote>
        );

      case "list": {
        const listItems = block.items.map((item, itemIdx) => {
          const itemKey = `${key}-li-${itemIdx}`;
          const itemText = item.contentLines.join("\n");
          const hasNestedBlocks =
            item.contentLines.length > 1 &&
            item.contentLines
              .slice(1)
              .some(
                (l) =>
                  matchListItem(l) !== null ||
                  parseFenceOpen(l) !== null ||
                  isBlockquoteLine(l) ||
                  l.trim() === "",
              );

          const body = hasNestedBlocks
            ? renderBlocks(parseBlocks(itemText), itemKey, depth + 1)
            : renderLinesWithBreaks(item.contentLines, itemKey);

          if (item.checked !== undefined) {
            return (
              <li
                key={itemKey}
                className="flex list-none items-start gap-2 -ml-5"
              >
                <span
                  aria-hidden="true"
                  className={`mt-0.5 inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded border text-[10px] ${
                    item.checked
                      ? "border-emerald-500/60 bg-emerald-500/20 text-emerald-300"
                      : "border-slate-600 bg-slate-900/80 text-transparent"
                  }`}
                >
                  {item.checked ? "✓" : ""}
                </span>
                <span className={item.checked ? "text-slate-400 line-through" : ""}>
                  {body}
                </span>
              </li>
            );
          }

          return (
            <li key={itemKey} className="leading-relaxed">
              {body}
            </li>
          );
        });

        if (block.ordered) {
          return (
            <ol
              key={key}
              start={block.start !== 1 ? block.start : undefined}
              className="my-1.5 ml-5 list-decimal space-y-1 marker:text-slate-400"
            >
              {listItems}
            </ol>
          );
        }

        return (
          <ul
            key={key}
            className="my-1.5 ml-5 list-disc space-y-1 marker:text-cyan-400/80"
          >
            {listItems}
          </ul>
        );
      }

      case "table": {
        const alignClass = (a: "left" | "center" | "right") =>
          a === "center"
            ? "text-center"
            : a === "right"
              ? "text-right"
              : "text-left";
        return (
          <div
            key={key}
            className="my-2 overflow-x-auto rounded-lg border border-slate-800 bg-slate-950/60"
          >
            <table className="w-full border-collapse text-xs">
              <thead className="border-b border-slate-800 bg-slate-900/80 text-slate-200">
                <tr>
                  {block.headers.map((header, colIdx) => (
                    <th
                      key={`${key}-h-${colIdx}`}
                      className={`px-3 py-2 font-semibold ${alignClass(block.alignments[colIdx] ?? "left")}`}
                    >
                      {renderInline(header, `${key}-hi-${colIdx}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {block.rows.map((row, rowIdx) => (
                  <tr
                    key={`${key}-r-${rowIdx}`}
                    className="transition hover:bg-slate-900/40"
                  >
                    {block.headers.map((_, colIdx) => (
                      <td
                        key={`${key}-c-${rowIdx}-${colIdx}`}
                        className={`px-3 py-2 text-slate-300 ${alignClass(block.alignments[colIdx] ?? "left")}`}
                      >
                        {renderInline(
                          row[colIdx] ?? "",
                          `${key}-ci-${rowIdx}-${colIdx}`,
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      }

      case "paragraph":
        return (
          <p key={key} className="leading-relaxed">
            {renderLinesWithBreaks(block.lines, key)}
          </p>
        );
    }
  });
}

/**
 * XSS-safe Markdown renderer built entirely with React elements.
 * Never uses dangerouslySetInnerHTML; unsafe link schemes are rendered as plain text.
 */
export function MarkdownContent({ content, className }: MarkdownContentProps) {
  const blocks = parseBlocks(content);
  return (
    <div
      className={`space-y-2 break-words text-sm leading-relaxed ${className ?? ""}`}
    >
      {renderBlocks(blocks, "md")}
    </div>
  );
}
