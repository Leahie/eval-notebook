import { useState, useEffect, useCallback, useRef } from "react";
import { useNavigate, useParams } from "@tanstack/react-router";
import { Title, Card, Button, Textarea, Loader, Center, Group, Text, Progress, Grid, Checkbox, Kbd, Modal, Table, Stack, TextInput, Badge, Collapse } from "@mantine/core";
import { useDebouncedValue, useHotkeys, getHotkeyHandler } from "@mantine/hooks";
import { api, Annotation, Golden, OtherLabel, Trace, TraceRow } from "../api";
import { LabelBadge } from "./Evals";
import { GoldenBadge, GraderBadge } from "./Evals";
import { rendererFor } from "../renderers";
import { CRITERIA, cycle } from "../criteria";
import { SessionBar } from "../Session";
import { RawTracePanel } from "../RawTrace";
import { TextNotesPanel } from "../TextNotes";

const TAG_KEYS = ["q", "w", "e", "r", "t", "y"];
const EMPTY: Annotation = { label: "", tags: [], notes: "", spatial_notes: [], line_notes: [], text_notes: [], visual_annotations: {}, golden: "" };
// G cycles the golden-set mark: must pass → must fail → clear
const nextGolden = (g: Golden): Golden => (g === "" ? "must_pass" : g === "must_pass" ? "must_fail" : "");
// undo stack shared across traces: [traceId, annotation before the change]
const undoStack: [string, Annotation][] = [];

function hasVisualAnnotations(annotations: Annotation["visual_annotations"]) {
  return Object.values(annotations ?? {}).some((v) => v !== null && v !== undefined);
}

function hasAnnotationContent(annotation: Annotation) {
  return !!annotation.notes ||
    annotation.spatial_notes.length > 0 ||
    (annotation.line_notes ?? []).length > 0 ||
    (annotation.text_notes ?? []).length > 0 ||
    hasVisualAnnotations(annotation.visual_annotations);
}

export function BinaryField({
  label,
  hotkey,
  question,
  value,
  onChange,
}: {
  label: string;
  hotkey: string;
  question: string;
  value: boolean | null | undefined;
  onChange: (value: boolean | null) => void;
}) {
  return (
    <Stack gap={2}>
      <Group justify="space-between" gap="xs" wrap="nowrap">
        <Text size="sm"><Kbd mr={6}>{hotkey.toUpperCase()}</Kbd>{label}</Text>
        <Button.Group>
          <Button size="compact-xs" color="green" variant={value === true ? "filled" : "outline"}
            onClick={() => onChange(value === true ? null : true)}>
            Yes
          </Button>
          <Button size="compact-xs" color="red" variant={value === false ? "filled" : "outline"}
            onClick={() => onChange(value === false ? null : false)}>
            No
          </Button>
        </Button.Group>
      </Group>
      <Text size="xs" c="dimmed">{question}</Text>
    </Stack>
  );
}

export function EvaluatePage() {
  const { evalName, traceId } = useParams({ from: "/evaluate/$evalName/$traceId" });
  const navigate = useNavigate();
  const [trace, setTrace] = useState<Trace | null>(null);
  const [group, setGroup] = useState<{ id: string; siblings: string[] } | null>(null);
  const [others, setOthers] = useState<Record<string, OtherLabel>>({});
  const [showOthers, setShowOthers] = useState(false);   // hidden until you ask, so teammates' labels don't anchor yours
  const [ann, setAnn] = useState<Annotation>(EMPTY);
  const [rows, setRows] = useState<TraceRow[]>([]);
  const [tags, setTags] = useState<string[]>([]);
  const [newTag, setNewTag] = useState("");
  const [help, setHelp] = useState(false);
  const notesRef = useRef<HTMLTextAreaElement>(null);
  const renderedRef = useRef<HTMLDivElement>(null);   // the rendered trace: text selected inside it can be highlighted and commented
  const [debouncedNotes] = useDebouncedValue(ann.notes, 600);
  const [debouncedSpatialNotes] = useDebouncedValue(JSON.stringify(ann.spatial_notes), 600);
  const [debouncedLineNotes] = useDebouncedValue(JSON.stringify(ann.line_notes), 600);
  const [debouncedTextNotes] = useDebouncedValue(JSON.stringify(ann.text_notes ?? []), 600);
  const [debouncedVisualAnnotations] = useDebouncedValue(JSON.stringify(ann.visual_annotations), 600);
  const savedNotes = useRef("");
  const savedSpatialNotes = useRef("[]");
  const savedLineNotes = useRef("[]");
  const savedTextNotes = useRef("[]");
  const savedVisualAnnotations = useRef(JSON.stringify(EMPTY.visual_annotations));

  useEffect(() => {
    setTrace(null);
    api.trace(evalName, traceId).then((d) => {
      setTrace(d.trace);
      setGroup(d.group ? { id: d.group, siblings: d.siblings } : null);
      setOthers(d.others ?? {});
      setShowOthers(false);
      const annotation = {
        ...d.annotation,
        spatial_notes: d.annotation.spatial_notes ?? [],
        line_notes: d.annotation.line_notes ?? [],
        text_notes: d.annotation.text_notes ?? [],
        visual_annotations: d.annotation.visual_annotations ?? {},
        golden: d.annotation.golden ?? "",
      };
      setAnn(annotation);
      savedNotes.current = d.annotation.notes;
      savedSpatialNotes.current = JSON.stringify(annotation.spatial_notes);
      savedLineNotes.current = JSON.stringify(annotation.line_notes);
      savedTextNotes.current = JSON.stringify(annotation.text_notes);
      savedVisualAnnotations.current = JSON.stringify(annotation.visual_annotations);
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
      savedSpatialNotes.current = JSON.stringify(next.spatial_notes ?? []);
      savedLineNotes.current = JSON.stringify(next.line_notes ?? []);
      savedTextNotes.current = JSON.stringify(next.text_notes ?? []);
      savedVisualAnnotations.current = JSON.stringify(next.visual_annotations ?? EMPTY.visual_annotations);
      api.save(evalName, traceId, next).then(() =>
        setRows((rs) => rs.map((r) => (r.id === traceId ? {
          ...r, label: next.label, tags: next.tags, golden: next.golden, has_notes: hasAnnotationContent(next),
        } : r)))
      );
    },
    [evalName, traceId]
  );

  // Debounced notes auto-save (pattern from the template)
  useEffect(() => {
    if (trace && debouncedNotes !== savedNotes.current) persist({ ...ann, notes: debouncedNotes });
  }, [debouncedNotes]);
  useEffect(() => {
    if (trace && debouncedSpatialNotes !== savedSpatialNotes.current) {
      persist({ ...ann, spatial_notes: JSON.parse(debouncedSpatialNotes) });
    }
  }, [debouncedSpatialNotes]);
  useEffect(() => {
    if (trace && debouncedLineNotes !== savedLineNotes.current) {
      persist({ ...ann, line_notes: JSON.parse(debouncedLineNotes) });
    }
  }, [debouncedLineNotes]);
  useEffect(() => {
    if (trace && debouncedTextNotes !== savedTextNotes.current) {
      persist({ ...ann, text_notes: JSON.parse(debouncedTextNotes) });
    }
  }, [debouncedTextNotes]);
  useEffect(() => {
    if (trace && debouncedVisualAnnotations !== savedVisualAnnotations.current) {
      persist({ ...ann, visual_annotations: JSON.parse(debouncedVisualAnnotations) });
    }
  }, [debouncedVisualAnnotations]);

  const idx = rows.findIndex((r) => r.id === traceId);
  const go = (i: number) => {
    if (i >= 0 && i < rows.length) navigate({ to: "/evaluate/$evalName/$traceId", params: { evalName, traceId: rows[i].id } });
  };
  const flushNotes = () => {
    if (
      ann.notes !== savedNotes.current ||
      JSON.stringify(ann.spatial_notes) !== savedSpatialNotes.current ||
      JSON.stringify(ann.line_notes) !== savedLineNotes.current ||
      JSON.stringify(ann.text_notes ?? []) !== savedTextNotes.current ||
      JSON.stringify(ann.visual_annotations) !== savedVisualAnnotations.current
    ) persist(ann);
  };
  const updateSpatialNotes = (spatialNotes: Annotation["spatial_notes"]) =>
    setAnn((current) => ({ ...current, spatial_notes: spatialNotes }));
  const updateLineNotes = (lineNotes: Annotation["line_notes"]) =>
    setAnn((current) => ({ ...current, line_notes: lineNotes }));
  const updateTextNotes = (textNotes: Annotation["text_notes"]) =>
    setAnn((current) => ({ ...current, text_notes: textNotes }));
  const setCriterion = (key: string, value: boolean | null) =>
    setAnn((current) => ({ ...current, visual_annotations: { ...current.visual_annotations, [key]: value } }));
  const cycleCriterion = (key: string) => setCriterion(key, cycle(ann.visual_annotations?.[key]));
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
  const setLabel = (label: Annotation["label"]) => persist({ ...ann, label: ann.label === label ? "" : label }, ann);
  const setGolden = (golden: Golden) => persist({ ...ann, golden: ann.golden === golden ? "" : golden }, ann);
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
        savedSpatialNotes.current = JSON.stringify(a.spatial_notes ?? []);
        savedLineNotes.current = JSON.stringify(a.line_notes ?? []);
        savedTextNotes.current = JSON.stringify(a.text_notes ?? []);
        savedVisualAnnotations.current = JSON.stringify(a.visual_annotations ?? EMPTY.visual_annotations);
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
    ["g", () => persist({ ...ann, golden: nextGolden(ann.golden) }, ann)],
    ["u", undo],
    ["n", (e) => { e.preventDefault(); notesRef.current?.focus(); }],
    ["mod+Enter", next],
    ["shift+/", () => setHelp((h) => !h)],
    ["Escape", () => setHelp(false)],
    ...TAG_KEYS.slice(0, tags.length).map((k, i) => [k, () => toggleTag(tags[i])] as [string, () => void]),
    ...CRITERIA.map((c) => [c.hotkey, () => cycleCriterion(c.key)] as [string, () => void]),
  ]);

  if (!trace)
    return (
      <Center h={200}>
        <Loader />
      </Center>
    );

  const Renderer = rendererFor(trace.eval);
  const labeled = rows.filter((r) => r.label).length;
  // group number = order of first appearance in the trace list (matches the groups table)
  const groupOrder = rows.map((r) => r.group).filter((g, i, a): g is string => !!g && a.indexOf(g) === i);
  const groupIndex = group ? groupOrder.indexOf(group.id) + 1 : 0;
  const g = trace.grader;

  return (
    <>
      <Group justify="space-between" mb="xs">
        <Group>
          <Button variant="subtle" size="xs" onClick={() => navigate({ to: "/", search: { eval: evalName, view: undefined } })}>
            ← all traces
          </Button>
          <Title order={4}>
            Trace {idx + 1} / {rows.length} · <code>{trace.id}</code>
          </Title>
          <Text size="sm" c="dimmed">
            {trace.model} · {trace.condition}{trace.experiment ? <> · run <code>{trace.experiment}</code></> : null}
          </Text>
          {group && (
            <Group gap={4}>
              <Badge
                variant="outline"
                style={{ cursor: "pointer", maxWidth: 260, textTransform: "none" }}
                title={group.id}
                onClick={() => navigate({ to: "/group/$evalName/$groupId", params: { evalName, groupId: group.id } })}
              >
                Group {groupIndex} · {group.id}
              </Badge>
              <Text size="xs" c="dimmed">output {group.siblings.indexOf(traceId) + 1} of {group.siblings.length} ·</Text>
              {group.siblings.map((id, i) => (
                <Button key={id} size="compact-xs" variant={id === traceId ? "filled" : "subtle"}
                  onClick={() => navigate({ to: "/evaluate/$evalName/$traceId", params: { evalName, traceId: id } })}>
                  {i + 1}
                </Button>
              ))}
              <Button size="compact-xs" variant="light"
                onClick={() => navigate({ to: "/group/$evalName/$groupId", params: { evalName, groupId: group.id } })}>
                grade group
              </Button>
            </Group>
          )}
        </Group>
        <Group>
          <SessionBar evalName={evalName} labeled={labeled} />
          <Text size="sm" c="dimmed">·</Text>
          <Text size="sm">{labeled} / {rows.length} labeled</Text>
          <Progress value={rows.length ? (100 * labeled) / rows.length : 0} w={160} />
        </Group>
      </Group>

      <Grid>
        <Grid.Col span={{ base: 12, md: 8 }}>
          <Card withBorder>
            <div ref={renderedRef} data-anchor="trace">
              <Renderer
                trace={trace}
                evalName={evalName}
                spatialNotes={ann.spatial_notes}
                onSpatialNotesChange={updateSpatialNotes}
              />
              <RawTracePanel trace={trace} lineNotes={ann.line_notes ?? []} onChange={updateLineNotes} />
            </div>
            <TextNotesPanel containerRef={renderedRef} traceId={traceId} notes={ann.text_notes ?? []} onChange={updateTextNotes} />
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
                {g?.score !== undefined && g.score !== null && (
                  <Text size="sm">
                    {typeof g.score === "object"
                      ? Object.entries(g.score).filter(([, v]) => v != null).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ")
                      : `score ${String(g.score)}`}
                  </Text>
                )}
              </Group>
              {g?.detail && (
                <Text size="xs" c="dimmed" mt={4}>
                  {g.detail}
                </Text>
              )}
            </Card>

            {Object.keys(others).length > 0 && (
              <Card withBorder>
                <Group justify="space-between">
                  <Text fw={600} size="sm">Teammates ({Object.keys(others).length})</Text>
                  <Button size="compact-xs" variant="subtle" onClick={() => setShowOthers((s) => !s)}>
                    {showOthers ? "hide" : ann.label ? "show" : "show (label yours first)"}
                  </Button>
                </Group>
                <Collapse in={showOthers}>
                  <Stack gap="xs" mt="xs">
                    {Object.entries(others).map(([who, o]) => (
                      <div key={who}>
                        <Group gap={6} wrap="nowrap">
                          <Text size="sm" fw={500}>{who}</Text>
                          <LabelBadge label={o.label} />
                          {o.golden && <GoldenBadge golden={o.golden} />}
                          {CRITERIA.map((c) => {
                            const v = o.visual_annotations?.[c.key];
                            return v == null ? null : (
                              <Badge key={c.key} size="xs" variant="light" color={v ? "green" : "red"}>{c.label}: {v ? "yes" : "no"}</Badge>
                            );
                          })}
                        </Group>
                        {o.tags.length > 0 && <Text size="xs" c="dimmed">tags: {o.tags.join(", ")}</Text>}
                        {o.notes && <Text size="xs" c="dimmed" style={{ whiteSpace: "pre-wrap" }}>{o.notes}</Text>}
                      </div>
                    ))}
                  </Stack>
                </Collapse>
                {!showOthers && <Text size="xs" c="dimmed" mt={4}>Hidden so their call does not anchor yours.</Text>}
              </Card>
            )}

            <Card withBorder>
              <Text fw={600} size="sm" mb="xs">Criteria (yes / no)</Text>
              <Stack gap="sm" mt="sm">
                {CRITERIA.map((c) => (
                  <BinaryField
                    key={c.key}
                    label={c.label}
                    hotkey={c.hotkey}
                    question={c.question}
                    value={ann.visual_annotations?.[c.key]}
                    onChange={(v) => setCriterion(c.key, v)}
                  />
                ))}
              </Stack>
              <Text size="xs" c="dimmed" mt="xs">Key cycles yes → no → clear · auto-saves</Text>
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

              <Group gap="xs" mt="sm" align="center">
                <Text size="xs" c="dimmed"><Kbd mr={4}>G</Kbd>golden set:</Text>
                <Button size="compact-xs" color="yellow" variant={ann.golden === "must_pass" ? "filled" : "outline"} onClick={() => setGolden("must_pass")}>
                  must pass
                </Button>
                <Button size="compact-xs" color="orange" variant={ann.golden === "must_fail" ? "filled" : "outline"} onClick={() => setGolden("must_fail")}>
                  must fail
                </Button>
                {ann.golden && <GoldenBadge golden={ann.golden} />}
              </Group>
              <Text size="xs" c="dimmed" mt={2}>Mark clear-cut examples. Every evaluator must get these right.</Text>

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
              ["G", "golden set: must pass → must fail → clear"],
              ["U", "undo last label or tag change"],
              ["Q W E R T Y", "toggle failure-mode tags"],
              [CRITERIA.map((c) => c.hotkey.toUpperCase()).join(" "), "criteria: yes → no → clear"],
              ["N", "focus notes (Esc to leave)"],
              ["select text", "highlight a passage of the trace and comment on it"],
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
