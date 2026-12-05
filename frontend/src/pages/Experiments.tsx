import { useEffect, useState } from "react";
import { useNavigate, useParams } from "@tanstack/react-router";
import { Badge, Button, Card, Code, Collapse, Group, Loader, Stack, Table, Text, Textarea, TextInput, Title } from "@mantine/core";
import { useDebouncedValue } from "@mantine/hooks";
import { api, Experiment, ExperimentRun } from "../api";

const pct = (a: number, b: number) => (b ? `${Math.round((100 * a) / b)}%` : "n/a");

// Experiments log: one entry per "change one thing and repeat" loop, plus a Markdown summary
// (stats + learnings) to paste into the team channel. Saved to data/<eval>/experiments.json.
export function ExperimentsPage() {
  const { evalName } = useParams({ from: "/experiments/$evalName" });
  const navigate = useNavigate();
  const [exps, setExps] = useState<Experiment[] | null>(null);
  const [summary, setSummary] = useState<string>("");
  const [showSummary, setShowSummary] = useState(false);
  const [copied, setCopied] = useState(false);
  const [debounced] = useDebouncedValue(JSON.stringify(exps), 700);
  const [saved, setSaved] = useState<string>("");
  const [runs, setRuns] = useState<ExperimentRun[]>([]);

  useEffect(() => {
    api.experiments(evalName).then((e) => {
      setExps(e);
      setSaved(JSON.stringify(e));
    });
  }, [evalName]);
  useEffect(() => {
    api.experimentRuns(evalName).then(setRuns).catch(() => setRuns([]));
  }, [evalName]);
  useEffect(() => {
    if (exps && debounced !== saved && debounced !== "null") {
      api.setExperiments(evalName, exps).then(() => setSaved(debounced));
    }
  }, [debounced]);

  const loadSummary = () =>
    api.summary(evalName).then((md) => {
      setSummary(md);
      setShowSummary(true);
    });
  const copy = async () => {
    const md = summary || (await api.summary(evalName));
    setSummary(md);
    await navigator.clipboard.writeText(md);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  if (!exps) return <Loader />;

  const add = () =>
    setExps([
      ...exps,
      { id: crypto.randomUUID(), name: `Experiment ${exps.length + 1}`, date: new Date().toISOString().slice(0, 10),
        hypothesis: "", learnings: "", next: "" },
    ]);
  const update = (id: string, patch: Partial<Experiment>) => setExps(exps.map((e) => (e.id === id ? { ...e, ...patch } : e)));
  const remove = (id: string) => setExps(exps.filter((e) => e.id !== id));

  return (
    <>
      <Group justify="space-between" mb="sm">
        <Title order={2}>Experiments · {evalName}</Title>
        <Group>
          <Button variant="subtle" onClick={() => navigate({ to: "/", search: { eval: evalName, view: undefined } })}>← traces</Button>
          <Button variant="outline" onClick={() => navigate({ to: "/stats/$evalName", params: { evalName } })}>Stats</Button>
          <Button variant="default" onClick={loadSummary}>Preview summary</Button>
          <Button onClick={copy}>{copied ? "Copied ✓" : "Copy Markdown summary"}</Button>
        </Group>
      </Group>
      <Text size="sm" c="dimmed" mb="md">
        After each session: write what you changed, what you saw, and what to try next. The summary combines
        the Stats page with these notes so the team gets one paste. Auto-saves to <code>data/{evalName}/experiments.json</code>.
      </Text>

      <Collapse in={showSummary}>
        <Card withBorder mb="md">
          <Group justify="space-between" mb={4}>
            <Text fw={600} size="sm">Markdown summary</Text>
            <Button size="compact-xs" variant="subtle" onClick={() => setShowSummary(false)}>hide</Button>
          </Group>
          <Code block style={{ whiteSpace: "pre-wrap" }}>{summary}</Code>
        </Card>
      </Collapse>

      {runs.length > 1 && (
        <Card withBorder mb="md">
          <Text fw={600} size="sm" mb={4}>Runs (by trace experiment)</Text>
          <Table striped withRowBorders={false} fz="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>run</Table.Th><Table.Th>reviewed</Table.Th><Table.Th>human pass</Table.Th>
                <Table.Th>grader pass</Table.Th><Table.Th>golden</Table.Th><Table.Th>top failure modes</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {runs.map((r) => (
                <Table.Tr key={r.name}>
                  <Table.Td><code>{r.name}</code></Table.Td>
                  <Table.Td>{r.labeled} / {r.total}</Table.Td>
                  <Table.Td>{pct(r.pass, r.pass + r.fail)}</Table.Td>
                  <Table.Td>{pct(r.grader_pass, r.grader_n)}</Table.Td>
                  <Table.Td>{r.golden}</Table.Td>
                  <Table.Td>
                    <Group gap={4}>
                      {Object.entries(r.tags).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([k, v]) => (
                        <Badge key={k} size="xs" variant="light" color="red">{k}: {v}</Badge>
                      ))}
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Card>
      )}

      <Stack>
        {exps.length === 0 && (
          <Card withBorder>
            <Text size="sm" c="dimmed">No experiments logged yet. Add the first one after your first 30-trace session.</Text>
          </Card>
        )}
        {exps.map((e, i) => (
          <Card key={e.id} withBorder>
            <Group justify="space-between" mb="xs" wrap="nowrap">
              <Group gap="xs" wrap="nowrap" style={{ flex: 1 }}>
                <Text size="sm" c="dimmed">#{i + 1}</Text>
                <TextInput size="sm" value={e.name} onChange={(ev) => update(e.id, { name: ev.target.value })} style={{ flex: 1 }} placeholder="name, e.g. b01-x100 baseline" />
                <TextInput size="sm" value={e.date} onChange={(ev) => update(e.id, { date: ev.target.value })} w={130} placeholder="YYYY-MM-DD" />
              </Group>
              <Button size="compact-xs" variant="subtle" color="red" onClick={() => remove(e.id)}>remove</Button>
            </Group>
            <Textarea label="Change / hypothesis" placeholder="What did we change, and what did we expect?" autosize minRows={2}
              value={e.hypothesis} onChange={(ev) => update(e.id, { hypothesis: ev.target.value })} />
            <Textarea mt="xs" label="Learnings" placeholder="What did the labels and the stats show? Which failure modes dominate?" autosize minRows={3}
              value={e.learnings} onChange={(ev) => update(e.id, { learnings: ev.target.value })} />
            <Textarea mt="xs" label="Next" placeholder="The one thing to change next." autosize minRows={1}
              value={e.next} onChange={(ev) => update(e.id, { next: ev.target.value })} />
          </Card>
        ))}
        <Button variant="light" onClick={add}>+ New experiment</Button>
      </Stack>
    </>
  );
}
