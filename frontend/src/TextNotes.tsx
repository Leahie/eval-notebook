// Highlight a passage of the rendered trace and comment on it.
// Select text inside the rendered trace; a small "comment" button appears by the selection. The note stores the
// nearest `data-anchor` (e.g. "step:12") and the selected text; on every render the quote is searched for inside
// that anchor and painted with the CSS Custom Highlight API, so highlights survive re-renders and collapsing.
import { useCallback, useEffect, useRef, useState } from "react";
import { ActionIcon, Button, Group, Stack, Text, TextInput } from "@mantine/core";
import type { TextNote } from "./api";

const HL = "trace-note";
const HL_ACTIVE = "trace-note-active";
const highlightsSupported = () => typeof CSS !== "undefined" && "highlights" in CSS && typeof (window as any).Highlight === "function";

// All text nodes under `root` with their offsets in the concatenated text.
function textNodes(root: Node): { node: Text; start: number }[] {
  const out: { node: Text; start: number }[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let pos = 0;
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const el = n.parentElement;
    if (el && (el.tagName === "SCRIPT" || el.tagName === "STYLE" || el.tagName === "INPUT" || el.tagName === "TEXTAREA")) continue;
    out.push({ node: n as Text, start: pos });
    pos += (n as Text).data.length;
  }
  return out;
}

// Find `quote` inside `root` and return a Range over it. Whitespace runs match loosely, since a selection
// spanning several elements reads newlines that are not in any text node.
function findRange(root: Element, quote: string): Range | null {
  const nodes = textNodes(root);
  if (!nodes.length || !quote.trim()) return null;
  const text = nodes.map((n) => n.node.data).join("");
  let start = text.indexOf(quote);
  let end = start + quote.length;
  if (start < 0) {
    const pattern = quote.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s*");
    const m = new RegExp(pattern).exec(text);
    if (!m) return null;
    start = m.index;
    end = start + m[0].length;
  }
  const locate = (offset: number, isEnd: boolean) => {
    for (let i = nodes.length - 1; i >= 0; i--) {
      const { node, start: s } = nodes[i];
      if (offset > s || (offset === s && (!isEnd || i === 0))) return { node, offset: Math.min(offset - s, node.data.length) };
    }
    return { node: nodes[0].node, offset: 0 };
  };
  const a = locate(start, false);
  const b = locate(end, true);
  const range = document.createRange();
  range.setStart(a.node, a.offset);
  range.setEnd(b.node, b.offset);
  return range;
}

function anchorFor(container: HTMLElement, anchor: string): Element {
  if (anchor !== "trace") {
    const el = Array.from(container.querySelectorAll("[data-anchor]")).find((e) => e.getAttribute("data-anchor") === anchor);
    if (el) return el;
  }
  return container;
}

export function TextNotesPanel({
  containerRef,
  traceId,
  notes,
  onChange,
}: {
  containerRef: React.RefObject<HTMLElement | null>;
  traceId: string;
  notes: TextNote[];
  onChange: (notes: TextNote[]) => void;
}) {
  const [pending, setPending] = useState<{ anchor: string; quote: string; x: number; y: number } | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [missing, setMissing] = useState<Set<string>>(new Set());
  const inputs = useRef(new Map<string, HTMLInputElement>());
  const supported = highlightsSupported();

  // Paint the highlights: re-run when notes change, when the trace changes, and after the rendered DOM mutates.
  const paint = useCallback(() => {
    const root = containerRef.current;
    if (!root || !supported) return;
    const Highlight = (window as any).Highlight;
    const all = new Highlight();
    const act = new Highlight();
    const lost = new Set<string>();
    for (const n of notes) {
      const r = findRange(anchorFor(root, n.anchor), n.quote);
      if (!r) { lost.add(n.id); continue; }
      (n.id === active ? act : all).add(r);
    }
    (CSS as any).highlights.set(HL, all);
    (CSS as any).highlights.set(HL_ACTIVE, act);
    setMissing((m) => (m.size === lost.size && [...lost].every((id) => m.has(id)) ? m : lost));
  }, [containerRef, notes, active, supported]);

  useEffect(() => {
    paint();
    const root = containerRef.current;
    if (!root || !supported) return;
    let t: ReturnType<typeof setTimeout> | undefined;
    const obs = new MutationObserver(() => { clearTimeout(t); t = setTimeout(paint, 80); });
    obs.observe(root, { childList: true, subtree: true, characterData: true });
    return () => { obs.disconnect(); clearTimeout(t); };
  }, [paint, traceId]);
  useEffect(() => () => { if (supported) { (CSS as any).highlights.delete(HL); (CSS as any).highlights.delete(HL_ACTIVE); } }, [supported]);
  useEffect(() => { setPending(null); setActive(null); }, [traceId]);

  // Offer a comment button when the user selects text inside the rendered trace.
  useEffect(() => {
    const root = containerRef.current;
    if (!root) return;
    const onUp = () => {
      setTimeout(() => {
        const sel = window.getSelection();
        const tag = document.activeElement?.tagName;
        if (!sel || sel.isCollapsed || tag === "INPUT" || tag === "TEXTAREA") { setPending(null); return; }
        const quote = sel.toString().trim();
        const node = sel.anchorNode;
        if (!quote || !node || !root.contains(node) || !root.contains(sel.focusNode)) { setPending(null); return; }
        const el = (node.nodeType === Node.TEXT_NODE ? node.parentElement : (node as Element))?.closest("[data-anchor]");
        const rect = sel.getRangeAt(0).getBoundingClientRect();
        setPending({ anchor: el?.getAttribute("data-anchor") || "trace", quote, x: rect.left + rect.width / 2, y: rect.bottom });
      }, 0);
    };
    const onDown = (e: MouseEvent) => { if (!(e.target as Element)?.closest?.("[data-comment-button]")) setPending(null); };
    root.addEventListener("mouseup", onUp);
    document.addEventListener("mousedown", onDown);
    return () => { root.removeEventListener("mouseup", onUp); document.removeEventListener("mousedown", onDown); };
  }, [containerRef]);

  useEffect(() => { if (active) inputs.current.get(active)?.focus(); }, [active, notes.length]);

  const add = () => {
    if (!pending) return;
    const note: TextNote = { id: crypto.randomUUID(), anchor: pending.anchor, quote: pending.quote, note: "" };
    onChange([...notes, note]);
    setPending(null);
    window.getSelection()?.removeAllRanges();
    setActive(note.id);
  };
  const jump = (n: TextNote) => {
    setActive(n.id);
    const root = containerRef.current;
    if (!root) return;
    const r = findRange(anchorFor(root, n.anchor), n.quote);
    (r?.startContainer.parentElement ?? anchorFor(root, n.anchor)).scrollIntoView({ block: "center", behavior: "smooth" });
  };

  return (
    <>
      <style>{`::highlight(${HL}) { background: #fde68a; color: inherit; } ::highlight(${HL_ACTIVE}) { background: #f59e0b; color: inherit; }`}</style>
      {pending && (
        <Button
          data-comment-button
          size="compact-xs"
          style={{ position: "fixed", left: pending.x, top: pending.y + 6, transform: "translateX(-50%)", zIndex: 300 }}
          onMouseDown={(e) => e.preventDefault()}
          onClick={add}
        >
          comment on selection
        </Button>
      )}
      <Group gap="xs" mt="sm" align="baseline">
        <Text fw={600} size="sm">Highlights{notes.length ? ` (${notes.length})` : ""}</Text>
        <Text size="xs" c="dimmed">
          select any text in the trace above, then click “comment on selection”
          {supported ? "" : " · this browser cannot paint the highlights, the quotes are listed here"}
        </Text>
      </Group>
      {notes.length > 0 && (
        <Stack gap={4} mt={4}>
          {notes.map((n, i) => (
            <Group key={n.id} gap="xs" wrap="nowrap" align="center">
              <Text
                size="xs"
                c={missing.has(n.id) ? "red" : active === n.id ? "orange" : "dimmed"}
                style={{ minWidth: 0, maxWidth: 300, cursor: "pointer", fontStyle: "italic" }}
                lineClamp={1}
                title={`${n.anchor}: ${n.quote}${missing.has(n.id) ? " (not found in the current view, maybe collapsed)" : ""}`}
                onClick={() => jump(n)}
              >
                {i + 1} · “{n.quote}”
              </Text>
              <TextInput
                ref={(el) => { if (el) inputs.current.set(n.id, el); else inputs.current.delete(n.id); }}
                size="xs"
                style={{ flex: 1 }}
                placeholder="What is wrong (or right) here?"
                aria-label={`Comment on highlight ${i + 1}`}
                value={n.note}
                onFocus={() => setActive(n.id)}
                onChange={(e) => onChange(notes.map((x) => (x.id === n.id ? { ...x, note: e.currentTarget.value } : x)))}
              />
              <ActionIcon size="sm" variant="subtle" color="red" title="Remove highlight" aria-label={`Remove highlight ${i + 1}`}
                onClick={() => { onChange(notes.filter((x) => x.id !== n.id)); if (active === n.id) setActive(null); }}>
                ×
              </ActionIcon>
            </Group>
          ))}
        </Stack>
      )}
    </>
  );
}
