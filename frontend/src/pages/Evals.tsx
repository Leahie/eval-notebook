import { useState, useEffect, useRef } from "react";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { Title, Card, Table, Button, Loader, Center, Group, SegmentedControl, Badge, Progress, Text, Anchor } from "@mantine/core";
import { api, EvalInfo, Golden, GroupRow, TraceRow, UploadResult } from "../api";
import { GROUP_CRITERIA } from "../criteria";

export const GoldenBadge = ({ golden }: { golden: Golden }) =>
  golden ? (
    <Badge size="xs" variant="light" color={golden === "must_pass" ? "yellow" : "orange"} title="golden set">
      ★ {golden === "must_pass" ? "must pass" : "must fail"}
    </Badge>
  ) : null;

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

const FILTERS = ["all", "unlabeled", "pass", "fail", "defer", "disagree", "team-disagree", "nobody-yet", "golden"];

// Every human label on a trace: yours plus teammates'. Used for the team filters.
const humanLabels = (r: TraceRow) => [r.label, ...Object.values(r.others ?? {})].filter((l) => l === "pass" || l === "fail");
const SORTS = [
  { value: "file", label: "file order" },
  { value: "best", label: "best first" },
  { value: "worst", label: "worst first" },
];
type Sort = "file" | "best" | "worst";

// Quality score for one output. Human judgment weighs most, then the binary criteria, then the grader.
// Unjudged traces score 0, so with "best first" they sit between the passes and the fails.
export function traceScore(r: TraceRow): number {
  let s = 0;
  if (r.label === "pass") s += 4;
  if (r.label === "fail") s -= 4;
  if (r.golden === "must_pass") s += 2;
  if (r.golden === "must_fail") s -= 2;
  for (const v of Object.values(r.visual_annotations ?? {})) if (v != null) s += v ? 1 : -1;
  if (r.grader_pass != null) s += r.grader_pass ? 0.5 : -0.5;
  return s;
}

// Group score: its own rubric, plus the average of its outputs (so a prompt with 3 passes beats one with 1).
export function groupScore(g: GroupRow): number {
  let s = 0;
  for (const v of Object.values(g.criteria ?? {})) if (v != null) s += v ? 2 : -2;
  if (g.traces.length) {
    const per = g.traces.map((t) => {
      let x = 0;
      if (t.label === "pass") x += 4;
      if (t.label === "fail") x -= 4;
      for (const v of Object.values(t.visual_annotations ?? {})) if (v != null) x += v ? 1 : -1;
      if (t.grader_pass != null) x += t.grader_pass ? 0.5 : -0.5;
      return x;
    });
    s += per.reduce((a, b) => a + b, 0) / per.length;
  }
  return s;
}

function sorted<T>(items: T[], sort: Sort, score: (x: T) => number): T[] {
  if (sort === "file") return items;
  const sign = sort === "best" ? -1 : 1;
  return [...items].sort((a, b) => sign * (score(a) - score(b)));
}

export function applyFilter(rows: TraceRow[], f: string) {
  if (f === "unlabeled") return rows.filter((r) => !r.label);
  if (f === "golden") return rows.filter((r) => !!r.golden);
  if (f === "team-disagree") return rows.filter((r) => new Set(humanLabels(r)).size > 1);
  if (f === "nobody-yet") return rows.filter((r) => !r.label && Object.keys(r.others ?? {}).length === 0);
  if (f === "disagree")
    return rows.filter((r) => (r.label === "pass" || r.label === "fail") && r.grader_pass != null && (r.label === "pass") !== r.grader_pass);
  if (f === "all") return rows;
  return rows.filter((r) => r.label === f);
}

// Upload a zip of traces (agent_traces.jsonl / trace .json files) or a bare .jsonl; the backend writes
// data/<eval>/traces.jsonl, grouping traces that share a brief. Labels already saved are kept.
export function UploadButton({ onDone }: { onDone: (r: UploadResult) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const pick = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.upload(file);
      setMsg(`${r.name}: ${r.added} new, ${r.updated} replaced · ${r.total} traces in ${r.groups} groups`);
      onDone(r);
    } catch (e) {
      setMsg(`upload failed: ${(e as Error).message}`);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };
  return (
    <Group gap={6}>
      <input ref={input} type="file" accept=".zip,.jsonl,.json" style={{ display: "none" }} onChange={(e) => pick(e.target.files?.[0])} />
      <Button variant="outline" size="xs" loading={busy} onClick={() => input.current?.click()} title="zip with agent_traces.jsonl / trace .json files, or a .jsonl">
        Upload traces
      </Button>
      {msg && <Text size="xs" c={msg.startsWith("upload failed") ? "red" : "dimmed"}>{msg}</Text>}
    </Group>
  );
}

export function IndexPage() {
  const search = useSearch({ from: "/" });
  const [evals, setEvals] = useState<EvalInfo[]>([]);
  const [current, setCurrent] = useState<string | undefined>(search.eval);
  const [rows, setRows] = useState<TraceRow[]>([]);
  const [groups, setGroups] = useState<GroupRow[]>([]);
  const [view, setView] = useState<"traces" | "groups">(search.view ?? "traces");
  const [filter, setFilter] = useState("all");
  const [sort, setSort] = useState<Sort>("file");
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
    if (current) {
      api.traces(current).then(setRows);
      api.groups(current).then(setGroups);
    }
  }, [current]);

  if (loading)
    return (
      <Center h={200}>
        <Loader />
      </Center>
    );
  const uploaded = (r: UploadResult) => {
    api.evals().then(setEvals);
    setCurrent(r.name);
    setView("traces");
    navigate({ to: "/", search: { eval: r.name, view: undefined } });
    if (current === r.name) {
      api.traces(r.name).then(setRows);
      api.groups(r.name).then(setGroups);
    }
  };
  if (!evals.length)
    return (
      <Card withBorder>
        <Title order={3}>No evals yet</Title>
        <Text mb="sm">
          Run an adapter to create <code>data/&lt;eval&gt;/traces.jsonl</code>, e.g. <code>python adapters/voice.py</code>, or upload a zip of traces.
        </Text>
        <UploadButton onDone={uploaded} />
      </Card>
    );

  const shown = sorted(applyFilter(rows, filter), sort, traceScore);
  const shownGroups = sorted(groups, sort, groupScore);
  const labeled = rows.filter((r) => r.label).length;
  const firstUnlabeled = rows.find((r) => !r.label) ?? rows[0];
  const open = (id: string) => navigate({ to: "/evaluate/$evalName/$traceId", params: { evalName: current!, traceId: id } });
  const openGroup = (id: string) => navigate({ to: "/group/$evalName/$groupId", params: { evalName: current!, groupId: id } });
  const gradedGroups = groups.filter((g) => g.graded).length;
  const firstUngraded = groups.find((g) => !g.graded) ?? groups[0];
  const hasGroups = groups.length > 0;

  return (
    <>
      <Group justify="space-between" mb="sm">
        <Group>
          <Title order={2}>{view === "groups" ? "Groups" : "Traces"}</Title>
          <SegmentedControl
            value={current}
            onChange={(v) => {
              setCurrent(v);
              navigate({ to: "/", search: { eval: v, view: view === "groups" ? "groups" : undefined } });
            }}
            data={evals.map((e) => ({ value: e.name, label: `${e.name} (${e.count})` }))}
          />
          {hasGroups && (
            <SegmentedControl
              value={view}
              onChange={(v) => {
                setView(v as "traces" | "groups");
                navigate({ to: "/", search: { eval: current, view: v === "groups" ? "groups" : undefined } });
              }}
              data={[
                { value: "traces", label: `traces (${rows.length})` },
                { value: "groups", label: `groups (${groups.length})` },
              ]}
            />
          )}
        </Group>
        <Group>
          {view === "groups" ? (
            <Button disabled={!firstUngraded} onClick={() => firstUngraded && openGroup(firstUngraded.id)}>
              {gradedGroups ? "Continue grading groups" : "Start grading groups"}
            </Button>
          ) : (
            <Button disabled={!firstUnlabeled} onClick={() => firstUnlabeled && open(firstUnlabeled.id)}>
              {labeled ? "Continue reviewing" : "Start reviewing"}
            </Button>
          )}
          <Button variant="outline" onClick={() => navigate({ to: "/stats/$evalName", params: { evalName: current! } })}>
            Stats
          </Button>
          <Button variant="outline" onClick={() => navigate({ to: "/experiments/$evalName", params: { evalName: current! } })}>
            Experiments
          </Button>
          <Anchor href={api.exportUrl(current!, "export")} size="sm">
            Export CSV
          </Anchor>
          {hasGroups && (
            <Anchor href={api.exportUrl(current!, "export-groups")} size="sm">
              Export groups CSV
            </Anchor>
          )}
          <Anchor href={api.exportUrl(current!, "golden")} size="sm" title="must-pass / must-fail traces as JSONL with `expected`">
            Golden set
          </Anchor>
          <UploadButton onDone={uploaded} />
        </Group>
      </Group>

      {view === "groups" ? (
        <>
          <Group mb="sm" gap="md">
            <Text size="sm">
              {gradedGroups} / {groups.length} groups graded
            </Text>
            <Progress value={groups.length ? (100 * gradedGroups) / groups.length : 0} w={240} />
            <SegmentedControl size="xs" value={sort} onChange={(v) => setSort(v as Sort)} data={SORTS} />
            <Text size="xs" c="dimmed">A group is the outputs generated for the same prompt.</Text>
          </Group>
          <Card withBorder p={0}>
            <Table highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>#</Table.Th>
                  <Table.Th>Prompt / group</Table.Th>
                  <Table.Th>Outputs (grader → you)</Table.Th>
                  <Table.Th>Group rubric</Table.Th>
                  <Table.Th>Best</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {shownGroups.map((g) => (
                  <Table.Tr key={g.id} style={{ cursor: "pointer" }} onClick={() => openGroup(g.id)}>
                    <Table.Td>{g.index + 1}</Table.Td>
                    <Table.Td>
                      <Text size="sm" lineClamp={1} style={{ maxWidth: 420 }}>{g.summary || g.id}</Text>
                      <Text size="xs" c="dimmed">{g.traces.length} outputs{g.has_notes ? " ✎" : ""}</Text>
                    </Table.Td>
                    <Table.Td>
                      <Group gap={6}>
                        {g.traces.map((t) => (
                          <Group key={t.id} gap={2} wrap="nowrap">
                            <code style={{ fontSize: 11 }}>{t.id}</code>
                            <GraderBadge pass={t.grader_pass} />
                            <LabelBadge label={t.label} />
                          </Group>
                        ))}
                      </Group>
                    </Table.Td>
                    <Table.Td>
                      <Group gap={4}>
                        {GROUP_CRITERIA.map((c) => {
                          const v = g.criteria?.[c.key];
                          return (
                            <Badge key={c.key} size="xs" variant="light" color={v == null ? "gray" : v ? "green" : "red"}>
                              {c.label}: {v == null ? "–" : v ? "yes" : "no"}
                            </Badge>
                          );
                        })}
                      </Group>
                    </Table.Td>
                    <Table.Td>{g.best ? <code>★ {g.best}</code> : <Text size="xs" c="dimmed">–</Text>}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Card>
        </>
      ) : (
        <>
          <Group mb="sm" gap="md">
            <Text size="sm">
              {labeled} / {rows.length} labeled
            </Text>
            <Progress value={rows.length ? (100 * labeled) / rows.length : 0} w={240} />
            <SegmentedControl size="xs" value={filter} onChange={setFilter} data={FILTERS} />
            <SegmentedControl size="xs" value={sort} onChange={(v) => setSort(v as Sort)} data={SORTS} />
          </Group>

          <Card withBorder p={0}>
            <Table highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>#</Table.Th>
                  <Table.Th>ID</Table.Th>
                  {hasGroups && <Table.Th>Group</Table.Th>}
                  <Table.Th>Summary</Table.Th>
                  <Table.Th>Model / condition</Table.Th>
                  <Table.Th>Grader</Table.Th>
                  <Table.Th>Human</Table.Th>
                  <Table.Th>Team</Table.Th>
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
                    {hasGroups && (
                      <Table.Td>
                        {r.group && (
                          <Badge size="xs" variant="outline" style={{ cursor: "pointer", maxWidth: 200, textTransform: "none" }}
                            onClick={(e) => { e.stopPropagation(); openGroup(r.group!); }}>
                            Group {groups.findIndex((g) => g.id === r.group) + 1 || "?"} · {r.group}
                          </Badge>
                        )}
                      </Table.Td>
                    )}
                    <Table.Td>
                      <Text size="sm" lineClamp={1}>
                        {r.summary}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Text size="xs">
                        {r.model} · {r.condition}
                        {r.experiment && <Text span size="xs" c="dimmed"> · {r.experiment}</Text>}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <GraderBadge pass={r.grader_pass} />
                    </Table.Td>
                    <Table.Td>
                      <Group gap={4} wrap="nowrap">
                        <LabelBadge label={r.label} />
                        {r.has_notes ? <Text span size="xs">✎</Text> : null}
                        <GoldenBadge golden={r.golden} />
                      </Group>
                    </Table.Td>
                    <Table.Td>
                      <Group gap={4} wrap="nowrap">
                        {Object.entries(r.others ?? {}).map(([who, l]) => (
                          <Badge key={who} size="xs" variant="dot" color={l === "pass" ? "green" : l === "fail" ? "red" : "gray"}
                            style={{ textTransform: "none" }} title={`${who}: ${l}`}>
                            {who}
                          </Badge>
                        ))}
                      </Group>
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
      )}
    </>
  );
}
