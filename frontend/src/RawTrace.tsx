// The raw trace JSON with line numbers; click a line number to comment on that line.
// Comments are stored as line_notes [{line, text, note}] on the label (text = the line, kept for context).
import { useMemo, useState } from "react";
import { Button, Collapse, Text, Textarea } from "@mantine/core";
import type { LineNote, Trace } from "./api";

const mono = { fontFamily: "var(--mantine-font-family-monospace)", fontSize: 12, lineHeight: 1.45 } as const;

export function RawTracePanel({
  trace,
  lineNotes,
  onChange,
}: {
  trace: Trace;
  lineNotes: LineNote[];
  onChange: (notes: LineNote[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState<number | null>(null);
  const lines = useMemo(() => JSON.stringify(trace, null, 2).split("\n"), [trace]);
  const noteFor = (i: number) => lineNotes.find((n) => n.line === i);
  const setNote = (i: number, note: string) => {
    const rest = lineNotes.filter((n) => n.line !== i);
    onChange(note ? [...rest, { line: i, text: lines[i].trim(), note }].sort((a, b) => a.line - b.line) : rest);
  };
  const count = lineNotes.filter((n) => n.note).length;
  const width = String(lines.length).length;

  return (
    <>
      <Button variant="subtle" size="xs" mt="sm" onClick={() => setOpen((o) => !o)}>
        {open ? "▾" : "▸"} raw trace{count ? ` (${count} comment${count === 1 ? "" : "s"})` : ""}
      </Button>
      <Collapse in={open}>
        <Text size="xs" c="dimmed" mb={4}>click a line number to comment on that line</Text>
        <div style={{ ...mono, border: "1px solid var(--mantine-color-gray-3)", borderRadius: 4, overflowX: "auto" }}>
          {lines.map((text, i) => {
            const n = noteFor(i);
            const editing = active === i;
            return (
              <div key={i} style={{ background: n ? "var(--mantine-color-yellow-0)" : undefined }}>
                <div style={{ display: "flex", alignItems: "baseline" }}>
                  <span
                    onClick={() => setActive(editing ? null : i)}
                    title="comment on this line"
                    style={{
                      width: `${width + 2}ch`, flex: "none", textAlign: "right", paddingRight: 8, cursor: "pointer",
                      userSelect: "none", color: n ? "var(--mantine-color-yellow-8)" : "var(--mantine-color-gray-5)",
                      fontWeight: n ? 700 : 400,
                    }}
                  >
                    {n ? "●" : ""}{i + 1}
                  </span>
                  <pre style={{ margin: 0, whiteSpace: "pre", fontFamily: "inherit", fontSize: "inherit" }}>{text}</pre>
                </div>
                {(editing || n) && (
                  <div style={{ paddingLeft: `${width + 2}ch`, paddingRight: 8, paddingBottom: 4 }}>
                    {editing ? (
                      <Textarea
                        size="xs"
                        autosize
                        minRows={1}
                        autoFocus
                        placeholder="comment on this line"
                        value={n?.note ?? ""}
                        onChange={(e) => setNote(i, e.target.value)}
                        onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setActive(null); } }}
                      />
                    ) : (
                      <Text size="xs" c="yellow.9" style={{ cursor: "pointer", whiteSpace: "pre-wrap" }} onClick={() => setActive(i)}>
                        ↳ {n!.note}
                      </Text>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </Collapse>
    </>
  );
}
