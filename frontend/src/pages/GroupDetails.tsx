import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "@tanstack/react-router";
import { Badge, Button, Card, Center, Grid, Group, Kbd, Loader, Modal, Progress, SimpleGrid, Stack, Table, Text, Textarea, Title } from "@mantine/core";
import { getHotkeyHandler, useDebouncedValue, useHotkeys } from "@mantine/hooks";
import { api, GroupAnnotation, GroupDetail, GroupRow } from "../api";
import { GraderBadge, LabelBadge } from "./Evals";
import { BinaryField } from "./EvalDetails";
import { previewFor } from "../renderers";
import { CRITERIA, GROUP_CRITERIA, cycle } from "../criteria";

const BEST_KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9"];
const EMPTY: GroupAnnotation = { criteria: {}, best: null, notes: "" };
const undoStack: [string, GroupAnnotation][] = [];

const graded = (a: GroupAnnotation) => Object.values(a.criteria).some((v) => v != null) || !!a.best;

export function GroupPage() {
  const { evalName, groupId } = useParams({ from: "/group/$evalName/$groupId" });
  const navigate = useNavigate();
  const [detail, setDetail] = useState<GroupDetail | null>(null);
  const [ann, setAnn] = useState<GroupAnnotation>(EMPTY);
  const [rows, setRows] = useState<GroupRow[]>([]);
  const [help, setHelp] = useState(false);
  const notesRef = useRef<HTMLTextAreaElement>(null);
  const [debouncedNotes] = useDebouncedValue(ann.notes, 600);
  const savedNotes = useRef("");

  useEffect(() => {
    setDetail(null);
    api.group(evalName, groupId).then((d) => {
      setDetail(d);
      const a = { ...EMPTY, ...d.annotation, criteria: d.annotation.criteria ?? {} };
      setAnn(a);
      savedNotes.current = a.notes;
    });
    api.groups(evalName).then(setRows);
  }, [evalName, groupId]);

  const persist = useCallback(
    (next: GroupAnnotation, prev?: GroupAnnotation) => {
      if (prev) undoStack.push([groupId, prev]);
      setAnn(next);
      savedNotes.current = next.notes;
      api.saveGroup(evalName, groupId, next).then(() =>
        setRows((rs) => rs.map((r) => (r.id === groupId
          ? { ...r, criteria: next.criteria, best: next.best, has_notes: !!next.notes, graded: graded(next) }
          : r)))
      );
    },
    [evalName, groupId]
  );
  useEffect(() => {
    if (detail && debouncedNotes !== savedNotes.current) persist({ ...ann, notes: debouncedNotes });
  }, [debouncedNotes]);

  const idx = rows.findIndex((r) => r.id === groupId);
  const go = (i: number) => {
    if (i >= 0 && i < rows.length) navigate({ to: "/group/$evalName/$groupId", params: { evalName, groupId: rows[i].id } });
  };
  const flush = () => { if (ann.notes !== savedNotes.current) persist(ann); };
  const next = () => { flush(); go(idx + 1); };
  const prev = () => { flush(); go(idx - 1); };
  const nextUngraded = () => {
    flush();
    const after = [...rows.slice(idx + 1), ...rows.slice(0, idx)].find((r) => !r.graded);
    if (after) go(after.index);
  };
  const setCriterion = (key: string, value: boolean | null) =>
    persist({ ...ann, criteria: { ...ann.criteria, [key]: value } }, ann);
  const setBest = (id: string) => persist({ ...ann, best: ann.best === id ? null : id }, ann);
  const undo = () => {
    const last = undoStack.pop();
    if (!last) return;
    const [id, a] = last;
    api.saveGroup(evalName, id, a).then(() => {
      if (id === groupId) { setAnn(a); savedNotes.current = a.notes; }
      else navigate({ to: "/group/$evalName/$groupId", params: { evalName, groupId: id } });
      api.groups(evalName).then(setRows);
    });
  };

  const traceIds = detail?.traces.map((t) => t.trace.id) ?? [];
  useHotkeys([
    ["ArrowRight", next],
    ["ArrowLeft", prev],
    ["j", nextUngraded],
    ["u", undo],
    ["n", (e) => { e.preventDefault(); notesRef.current?.focus(); }],
    ["mod+Enter", next],
    ["shift+/", () => setHelp((h) => !h)],
    ["Escape", () => setHelp(false)],
    ...GROUP_CRITERIA.map((c) => [c.hotkey, () => setCriterion(c.key, cycle(ann.criteria[c.key]))] as [string, () => void]),
    ...BEST_KEYS.slice(0, traceIds.length).map((k, i) => [k, () => setBest(traceIds[i])] as [string, () => void]),
  ]);

  if (!detail)
    return (
      <Center h={200}>
        <Loader />
      </Center>
    );

  const Preview = previewFor(detail.traces[0]?.trace.eval ?? "default");
  const done = rows.filter((r) => r.graded).length;
  const n = detail.traces.length;

  return (
    <>
      <Group justify="space-between" mb="xs">
        <Group>
          <Button variant="subtle" size="xs" onClick={() => navigate({ to: "/", search: { eval: evalName, view: "groups" } })}>
            ← all groups
          </Button>
          <Title order={4}>Group {idx + 1} / {rows.length}</Title>
          <Text size="sm" c="dimmed" lineClamp={1} style={{ maxWidth: 520 }}>{detail.id}</Text>
        </Group>
        <Group>
          <Text size="sm">{done} graded</Text>
          <Progress value={rows.length ? (100 * done) / rows.length : 0} w={200} />
        </Group>
      </Group>

      <Grid>
        <Grid.Col span={{ base: 12, md: 8 }}>
          <SimpleGrid cols={{ base: 1, sm: Math.min(n, 2), lg: Math.min(n, 3) }}>
            {detail.traces.map(({ trace, annotation }, i) => {
              const isBest = ann.best === trace.id;
              return (
                <Card key={trace.id} withBorder style={isBest ? { borderColor: "var(--mantine-color-yellow-6)", borderWidth: 2 } : undefined}>
                  <Group justify="space-between" mb={4} wrap="nowrap">
                    <Text size="sm" fw={600}>
                      <Kbd mr={6}>{i + 1}</Kbd>
                      <code>{trace.id}</code>
                    </Text>
                    <Button size="compact-xs" color="yellow" variant={isBest ? "filled" : "outline"} onClick={() => setBest(trace.id)}>
                      {isBest ? "★ best" : "best"}
                    </Button>
                  </Group>
                  <Text size="xs" c="dimmed" mb={4}>{trace.model} · {trace.condition}</Text>
                  <Preview trace={trace} evalName={evalName} />
                  <Group gap={4} mt="xs">
                    <Text size="xs" c="dimmed">grader</Text>
                    <GraderBadge pass={trace.grader?.pass} />
                    <Text size="xs" c="dimmed">· you</Text>
                    <LabelBadge label={annotation.label} />
                  </Group>
                  <Group gap={4} mt={4}>
                    {CRITERIA.map((c) => {
                      const v = annotation.visual_annotations?.[c.key];
                      return (
                        <Badge key={c.key} size="xs" variant="light" color={v == null ? "gray" : v ? "green" : "red"}>
                          {c.label}: {v == null ? "–" : v ? "yes" : "no"}
                        </Badge>
                      );
                    })}
                    {annotation.tags.map((t) => <Badge key={t} size="xs" variant="outline">{t}</Badge>)}
                  </Group>
                  <Button mt="xs" size="compact-xs" variant="subtle"
                    onClick={() => navigate({ to: "/evaluate/$evalName/$traceId", params: { evalName, traceId: trace.id } })}>
                    open trace →
                  </Button>
                </Card>
              );
            })}
          </SimpleGrid>
        </Grid.Col>

        <Grid.Col span={{ base: 12, md: 4 }}>
          <Stack>
            <Card withBorder>
              <Text fw={600} size="sm" mb="xs">Group rubric (yes / no)</Text>
              <Stack gap="sm">
                {GROUP_CRITERIA.map((c) => (
                  <BinaryField key={c.key} label={c.label} hotkey={c.hotkey} question={c.question}
                    value={ann.criteria[c.key]} onChange={(v) => setCriterion(c.key, v)} />
                ))}
              </Stack>
              <Text size="xs" c="dimmed" mt="xs">Key cycles yes → no → clear · auto-saves</Text>
            </Card>

            <Card withBorder>
              <Text fw={600} size="sm">Best output</Text>
              <Text size="sm" mt={4}>
                {ann.best ? <>★ <code>{ann.best}</code></> : <Text span c="dimmed" size="sm">none picked · press 1–{n}</Text>}
              </Text>

              <Text fw={600} size="sm" mt="md" mb={4}>Notes <Kbd>N</Kbd></Text>
              <Textarea
                ref={notesRef}
                value={ann.notes}
                onChange={(e) => setAnn({ ...ann, notes: e.target.value })}
                onKeyDown={getHotkeyHandler([["mod+Enter", next], ["Escape", () => notesRef.current?.blur()]])}
                placeholder="How do the outputs compare? Auto-saves."
                autosize
                minRows={4}
              />
              <Group justify="space-between" mt="md">
                <Button variant="default" onClick={prev} disabled={idx <= 0}>← Prev</Button>
                <Button variant="default" onClick={nextUngraded}>Next ungraded <Kbd ml={6}>J</Kbd></Button>
                <Button onClick={next} disabled={idx >= rows.length - 1}>Next →</Button>
              </Group>
            </Card>
          </Stack>
        </Grid.Col>
      </Grid>

      <Modal opened={help} onClose={() => setHelp(false)} title="Hotkeys (group view)">
        <Table>
          <Table.Tbody>
            {[
              ["← / →", "previous / next group"],
              ["J", "next ungraded group"],
              [`1 – ${n}`, "pick the best output (press again to clear)"],
              [GROUP_CRITERIA.map((c) => c.hotkey.toUpperCase()).join(" "), "group criteria: yes → no → clear"],
              ["U", "undo last change"],
              ["N", "focus notes (Esc to leave)"],
              ["Ctrl+Enter", "save and next"],
              ["?", "toggle this guide"],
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
