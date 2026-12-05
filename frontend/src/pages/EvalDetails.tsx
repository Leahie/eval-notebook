import { useState, useEffect, useCallback, useRef } from "react";
import { useNavigate, useParams } from "@tanstack/react-router";
import { Title, Card, Button, Textarea, Loader, Center, Group, Text, Progress, Grid, Checkbox, Kbd, Modal, Table, Stack, TextInput, Code, Collapse } from "@mantine/core";
import { useDebouncedValue, useHotkeys, getHotkeyHandler } from "@mantine/hooks";
import { api, Annotation, Trace, TraceRow } from "../api";
import { GraderBadge } from "./Evals";
import { rendererFor } from "../renderers";

const TAG_KEYS = ["q", "w", "e", "r", "t", "y"];
const EMPTY: Annotation = { label: "", tags: [], notes: "", golden: "" };
const SESSION_GOAL = 30, SESSION_MIN = 30;
// Review session: start time + ids labeled since then (survives page changes, resets with the browser tab)
const session = (() => {
  let s = { start: Date.now(), ids: [] as string[] };
  try { s = JSON.parse(sessionStorage.getItem("review-session") || "") || s; } catch {}
  const save = () => { try { sessionStorage.setItem("review-session", JSON.stringify(s)); } catch {} };
  save();
  return { get: () => s, mark: (id: string) => { if (!s.ids.includes(id)) { s.ids.push(id); save(); } },
           reset: () => { s = { start: Date.now(), ids: [] }; save(); } };
})();
const GOLDEN_NEXT: Record<string, Annotation["golden"]> = { "": "must_pass", must_pass: "must_fail", must_fail: "" };
// undo stack shared across traces: [traceId, annotation before the change]
const undoStack: [string, Annotation][] = [];

export function EvaluatePage() {
  const { evalName, traceId } = useParams({ from: "/evaluate/$evalName/$traceId" });
  const navigate = useNavigate();
  const [trace, setTrace] = useState<Trace | null>(null);
  const [ann, setAnn] = useState<Annotation>(EMPTY);
  const [rows, setRows] = useState<TraceRow[]>([]);
  const [tags, setTags] = useState<string[]>([]);
  const [newTag, setNewTag] = useState("");
  const [help, setHelp] = useState(false);
  const [raw, setRaw] = useState(false);
  const notesRef = useRef<HTMLTextAreaElement>(null);
  const [debouncedNotes] = useDebouncedValue(ann.notes, 600);
  const savedNotes = useRef("");
  const [, tick] = useState(0);
  useEffect(() => { const t = setInterval(() => tick((x) => x + 1), 1000); return () => clearInterval(t); }, []);

  useEffect(() => {
    setTrace(null);
    api.trace(evalName, traceId).then((d) => {
      setTrace(d.trace);
      setAnn(d.annotation);
      savedNotes.current = d.annotation.notes;
    });
    api.traces(evalName).then(setRows);
  }, [evalName, traceId]);
  useEffect(() => {
    api.tags(evalName).then(setTags);
  }, [evalName]);

  const persist = useCallback(
    (next: Annotation, prev?: Annotation) => {
      if (prev) undoStack.push([traceId, prev]);
      setAnn(next);
      savedNotes.current = next.notes;
      api.save(evalName, traceId, next).then(() =>
        setRows((rs) => rs.map((r) => (r.id === traceId ? { ...r, label: next.label, tags: next.tags, has_notes: !!next.notes } : r)))
      );
    },
    [evalName, traceId]
  );

  // Debounced notes auto-save (pattern from the template)
  useEffect(() => {
    if (trace && debouncedNotes !== savedNotes.current) persist({ ...ann, notes: debouncedNotes });
  }, [debouncedNotes]);

  const idx = rows.findIndex((r) => r.id === traceId);
  const go = (i: number) => {
    if (i >= 0 && i < rows.length) navigate({ to: "/evaluate/$evalName/$traceId", params: { evalName, traceId: rows[i].id } });
  };
  const flushNotes = () => {
    if (ann.notes !== savedNotes.current) persist(ann);
  };
  const next = () => {
    flushNotes();
    go(idx + 1);
  };
  const prev = () => {
    flushNotes();
    go(idx - 1);
  };
  const nextUnlabeled = () => {
    flushNotes();
    const after = [...rows.slice(idx + 1), ...rows.slice(0, idx)].find((r) => !r.label);
    if (after) go(after.index);
  };
  const setLabel = (label: Annotation["label"]) => {
    if (label) session.mark(traceId);
    persist({ ...ann, label: ann.label === label ? "" : label }, ann);
  };
  const cycleGolden = () => persist({ ...ann, golden: GOLDEN_NEXT[ann.golden ?? ""] }, ann);
  const toggleTag = (t: string) =>
    persist({ ...ann, tags: ann.tags.includes(t) ? ann.tags.filter((x) => x !== t) : [...ann.tags, t] }, ann);
  const undo = () => {
    const last = undoStack.pop();
    if (!last) return;
    const [id, a] = last;
    api.save(evalName, id, a).then(() => {
      if (id === traceId) {
        setAnn(a);
        savedNotes.current = a.notes;
      } else navigate({ to: "/evaluate/$evalName/$traceId", params: { evalName, traceId: id } });
      api.traces(evalName).then(setRows);
    });
  };
  const addTag = () => {
    const t = newTag.trim();
    if (!t || tags.includes(t)) return;
    api.setTags(evalName, [...tags, t]).then(setTags);
    setNewTag("");
  };

  useHotkeys([
    ["ArrowRight", next],
    ["ArrowLeft", prev],
    ["j", nextUnlabeled],
    ["1", () => setLabel("pass")],
    ["2", () => setLabel("fail")],
    ["d", () => setLabel("defer")],
    ["u", undo],
    ["g", cycleGolden],
    ["n", (e) => { e.preventDefault(); notesRef.current?.focus(); }],
    ["mod+Enter", next],
    ["shift+/", () => setHelp((h) => !h)],
    ["Escape", () => setHelp(false)],
    ...TAG_KEYS.slice(0, tags.length).map((k, i) => [k, () => toggleTag(tags[i])] as [string, () => void]),
  ]);

  if (!trace)
    return (
      <Center h={200}>
        <Loader />
      </Center>
    );

  const Renderer = rendererFor(trace.eval);
  const labeled = rows.filter((r) => r.label).length;
  const g = trace.grader;
  const sess = session.get();
  const elapsed = Math.floor((Date.now() - sess.start) / 1000);
  const over = elapsed > SESSION_MIN * 60;

  return (
    <>
      <Group justify="space-between" mb="xs">
        <Group>
          <Button variant="subtle" size="xs" onClick={() => navigate({ to: "/", search: { eval: evalName } })}>
            ← all traces
          </Button>
          <Title order={4}>
            Trace {idx + 1} / {rows.length} · <code>{trace.id}</code>
          </Title>
          <Text size="sm" c="dimmed">
            {trace.model} · {trace.condition}
          </Text>
        </Group>
        <Group>
          <Text size="sm" c={over ? "red" : undefined}>
            session: {sess.ids.length}/{SESSION_GOAL} · {Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, "0")} of {SESSION_MIN}:00
          </Text>
          <Button size="compact-xs" variant="subtle" onClick={() => { session.reset(); tick((x) => x + 1); }}>new session</Button>
          <Text size="sm">{labeled} labeled</Text>
          <Progress value={rows.length ? (100 * labeled) / rows.length : 0} w={200} />
        </Group>
      </Group>

      <Grid>
        <Grid.Col span={{ base: 12, md: 8 }}>
          <Card withBorder>
            <Renderer trace={trace} evalName={evalName} />
            <Button variant="subtle" size="xs" mt="sm" onClick={() => setRaw((r) => !r)}>
              {raw ? "▾" : "▸"} raw trace
            </Button>
            <Collapse in={raw}>
              <Code block>{JSON.stringify(trace, null, 2)}</Code>
            </Collapse>
          </Card>
        </Grid.Col>

        <Grid.Col span={{ base: 12, md: 4 }}>
          <Stack>
            <Card withBorder>
              <Text fw={600} size="sm">
                Auto-grader
              </Text>
              <Group gap="xs" mt={4}>
                <GraderBadge pass={g?.pass} />
                {g?.score !== undefined && <Text size="sm">score {String(g.score)}</Text>}
              </Group>
              {g?.detail && (
                <Text size="xs" c="dimmed" mt={4}>
                  {g.detail}
                </Text>
              )}
            </Card>

            <Card withBorder>
              <Text fw={600} size="sm" mb="xs">
                Your label
              </Text>
              <Group gap="xs">
                <Button color="green" variant={ann.label === "pass" ? "filled" : "outline"} onClick={() => setLabel("pass")}>
                  <Kbd mr={6}>1</Kbd> Pass
                </Button>
                <Button color="red" variant={ann.label === "fail" ? "filled" : "outline"} onClick={() => setLabel("fail")}>
                  <Kbd mr={6}>2</Kbd> Fail
                </Button>
                <Button color="gray" variant={ann.label === "defer" ? "filled" : "outline"} onClick={() => setLabel("defer")}>
                  <Kbd mr={6}>D</Kbd> Defer
                </Button>
              </Group>

              <Group gap="xs" mt="sm">
                <Button size="xs" variant={ann.golden === "must_pass" ? "filled" : "light"} color="green" onClick={() => persist({ ...ann, golden: ann.golden === "must_pass" ? "" : "must_pass" }, ann)}>
                  must pass
                </Button>
                <Button size="xs" variant={ann.golden === "must_fail" ? "filled" : "light"} color="red" onClick={() => persist({ ...ann, golden: ann.golden === "must_fail" ? "" : "must_fail" }, ann)}>
                  must fail
                </Button>
                <Text size="xs" c="dimmed"><Kbd>G</Kbd> cycles · adds it to the golden set</Text>
              </Group>

              <Text fw={600} size="sm" mt="md" mb={4}>
                Failure modes
              </Text>
              {tags.length === 0 && (
                <Text size="xs" c="dimmed">
                  None yet. Write notes for 20 to 30 traces first, then add tags here.
                </Text>
              )}
              <Stack gap={4}>
                {tags.map((t, i) => (
                  <Checkbox
                    key={t}
                    checked={ann.tags.includes(t)}
                    onChange={() => toggleTag(t)}
                    label={
                      <>
                        {i < TAG_KEYS.length && <Kbd mr={6}>{TAG_KEYS[i].toUpperCase()}</Kbd>}
                        {t}
                      </>
                    }
                  />
                ))}
              </Stack>
              <Group gap={4} mt="xs">
                <TextInput size="xs" placeholder="new tag" value={newTag} onChange={(e) => setNewTag(e.target.value)}
                  onKeyDown={getHotkeyHandler([["Enter", addTag]])} />
                <Button size="xs" variant="light" onClick={addTag}>
                  add
                </Button>
              </Group>

              <Text fw={600} size="sm" mt="md" mb={4}>
                Notes <Kbd>N</Kbd>
              </Text>
              <Textarea
                ref={notesRef}
                value={ann.notes}
                onChange={(e) => setAnn({ ...ann, notes: e.target.value })}
                onKeyDown={getHotkeyHandler([
                  ["mod+Enter", next],
                  ["Escape", () => notesRef.current?.blur()],
                ])}
                placeholder="What went wrong (or right)? Auto-saves."
                autosize
                minRows={4}
              />
              <Group justify="space-between" mt="md">
                <Button variant="default" onClick={prev} disabled={idx <= 0}>
                  ← Prev
                </Button>
                <Button variant="default" onClick={nextUnlabeled}>
                  Next unlabeled <Kbd ml={6}>J</Kbd>
                </Button>
                <Button onClick={next} disabled={idx >= rows.length - 1}>
                  Next →
                </Button>
              </Group>
            </Card>
          </Stack>
        </Grid.Col>
      </Grid>

      <Modal opened={help} onClose={() => setHelp(false)} title="Hotkeys">
        <Table>
          <Table.Tbody>
            {[
              ["← / →", "previous / next trace"],
              ["J", "next unlabeled trace"],
              ["1 / 2 / D", "pass / fail / defer (press again to clear)"],
              ["U", "undo last label or tag change"],
              ["G", "cycle must pass / must fail / none (golden set)"],
              ["Q W E R T Y", "toggle failure-mode tags"],
              ["N", "focus notes (Esc to leave)"],
              ["Ctrl+Enter", "save and next"],
              ["?", "toggle this guide"],
              ...rendererFor(trace.eval).keys,
            ].map(([k, v]) => (
              <Table.Tr key={k}>
                <Table.Td><Kbd>{k}</Kbd></Table.Td>
                <Table.Td>{v}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Modal>
    </>
  );
}
