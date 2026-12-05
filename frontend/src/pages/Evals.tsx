import { useState, useEffect } from "react";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { Title, Card, Table, Button, Loader, Center, Group, SegmentedControl, Badge, Progress, Text, Anchor } from "@mantine/core";
import { api, EvalInfo, TraceRow } from "../api";

export const LabelBadge = ({ label }: { label: string }) =>
  label ? (
    <Badge color={label === "pass" ? "green" : label === "fail" ? "red" : "gray"} variant="filled">
      {label}
    </Badge>
  ) : (
    <Text size="xs" c="dimmed">
      unlabeled
    </Text>
  );

export const GraderBadge = ({ pass }: { pass: boolean | null | undefined }) =>
  pass === null || pass === undefined ? (
    <Text size="xs" c="dimmed">
      n/a
    </Text>
  ) : (
    <Badge color={pass ? "green" : "red"} variant="light">
      {pass ? "pass" : "fail"}
    </Badge>
  );

const FILTERS = ["all", "unlabeled", "pass", "fail", "defer", "disagree", "golden"];

export function applyFilter(rows: TraceRow[], f: string) {
  if (f === "unlabeled") return rows.filter((r) => !r.label);
  if (f === "disagree")
    return rows.filter((r) => (r.label === "pass" || r.label === "fail") && r.grader_pass != null && (r.label === "pass") !== r.grader_pass);
  if (f === "golden") return rows.filter((r) => r.golden);
  if (f === "all") return rows;
  return rows.filter((r) => r.label === f);
}

export function IndexPage() {
  const search = useSearch({ from: "/" });
  const [evals, setEvals] = useState<EvalInfo[]>([]);
  const [current, setCurrent] = useState<string | undefined>(search.eval);
  const [rows, setRows] = useState<TraceRow[]>([]);
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  useEffect(() => {
    api.evals().then((e) => {
      setEvals(e);
      if (!current && e.length) setCurrent(e[0].name);
      setLoading(false);
    });
  }, []);

  useEffect(() => {
    if (current) api.traces(current).then(setRows);
  }, [current]);

  if (loading)
    return (
      <Center h={200}>
        <Loader />
      </Center>
    );
  if (!evals.length)
    return (
      <Card withBorder>
        <Title order={3}>No evals yet</Title>
        <Text>
          Run an adapter to create <code>data/&lt;eval&gt;/traces.jsonl</code>, e.g. <code>python adapters/voice.py</code>.
        </Text>
      </Card>
    );

  const shown = applyFilter(rows, filter);
  const labeled = rows.filter((r) => r.label).length;
  const firstUnlabeled = rows.find((r) => !r.label) ?? rows[0];
  const open = (id: string) => navigate({ to: "/evaluate/$evalName/$traceId", params: { evalName: current!, traceId: id } });

  return (
    <>
      <Group justify="space-between" mb="sm">
        <Group>
          <Title order={2}>Traces</Title>
          <SegmentedControl
            value={current}
            onChange={(v) => {
              setCurrent(v);
              navigate({ to: "/", search: { eval: v } });
            }}
            data={evals.map((e) => ({ value: e.name, label: `${e.name} (${e.count})` }))}
          />
        </Group>
        <Group>
          <Button disabled={!firstUnlabeled} onClick={() => firstUnlabeled && open(firstUnlabeled.id)}>
            {labeled ? "Continue reviewing" : "Start reviewing"}
          </Button>
          <Button variant="outline" onClick={() => navigate({ to: "/experiments/$evalName", params: { evalName: current! } })}>
            Experiments
          </Button>
          <Button variant="outline" onClick={() => navigate({ to: "/stats/$evalName", params: { evalName: current! } })}>
            Stats
          </Button>
          <Anchor href={`/api/golden/${current}`} size="sm">
            Golden set
          </Anchor>
          <Anchor href={`/api/export/${current}`} size="sm">
            Export CSV
          </Anchor>
        </Group>
      </Group>

      <Group mb="sm" gap="md">
        <Text size="sm">
          {labeled} / {rows.length} labeled
        </Text>
        <Progress value={rows.length ? (100 * labeled) / rows.length : 0} w={240} />
        <SegmentedControl size="xs" value={filter} onChange={setFilter} data={FILTERS} />
      </Group>

      <Card withBorder p={0}>
        <Table highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>#</Table.Th>
              <Table.Th>ID</Table.Th>
              <Table.Th>Summary</Table.Th>
              <Table.Th>Model / condition</Table.Th>
              <Table.Th>Grader</Table.Th>
              <Table.Th>Human</Table.Th>
              <Table.Th>Tags</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {shown.map((r) => (
              <Table.Tr key={r.id} style={{ cursor: "pointer" }} onClick={() => open(r.id)}>
                <Table.Td>{r.index + 1}</Table.Td>
                <Table.Td>
                  <code>{r.id}</code>
                </Table.Td>
                <Table.Td>
                  <Text size="sm" lineClamp={1}>
                    {r.summary}
                  </Text>
                </Table.Td>
                <Table.Td>
                  <Text size="xs">
                    {r.model} · {r.condition}
                  </Text>
                </Table.Td>
                <Table.Td>
                  <GraderBadge pass={r.grader_pass} />
                </Table.Td>
                <Table.Td>
                  <LabelBadge label={r.label} />
                  {r.has_notes ? " ✎" : ""}
                  {r.golden ? <Badge ml={4} size="xs" variant="outline">{r.golden === "must_pass" ? "must pass" : "must fail"}</Badge> : null}
                </Table.Td>
                <Table.Td>
                  <Text size="xs">{r.tags.join(", ")}</Text>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Card>
    </>
  );
}
