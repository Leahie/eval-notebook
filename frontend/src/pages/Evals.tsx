import { useState, useEffect, useRef } from "react";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { Title, Card, Table, Button, Loader, Center, Group, SegmentedControl, Badge, Progress, Text, Anchor, Stack, TextInput } from "@mantine/core";
import { api, EvalInfo, Golden, GroupRow, TraceRow, UploadResult, DatasetInfo } from "../api";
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
export function UploadButton({ onDone, name = "", label = "Upload traces" }: { onDone: (r: UploadResult) => void; name?: string; label?: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const pick = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.upload(file, name);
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
        {label}
      </Button>
      {msg && <Text size="xs" c={msg.startsWith("upload failed") ? "red" : "dimmed"}>{msg}</Text>}
    </Group>
  );
}

// Home: the list of datasets. Each imported zip becomes one dataset (a folder under data/).
function DatasetsHome() {
  const navigate = useNavigate();
  const [sets, setSets] = useState<DatasetInfo[] | null>(null);
  const [name, setName] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const load = () => api.datasets().then(setSets);
  useEffect(() => {
    load();
  }, []);
  const open = (ev: string) => navigate({ to: "/", search: { eval: ev, view: undefined } });
  if (!sets)
    return (
      <Center h={200}>
        <Loader />
      </Center>
    );
  return (
    <>
      <Group justify="space-between" mb="sm" align="flex-end">
        <Title order={2}>Datasets</Title>
        <Group gap="xs" align="flex-end">
          <TextInput size="xs" label="Name (optional)" placeholder="defaults to the zip's name" value={name}
            onChange={(e) => setName(e.target.value)} w={220} />
          <UploadButton label="Import zip" name={name} onDone={(r) => { setName(""); load(); open(r.name); }} />
        </Group>
      </Group>
      <Text size="sm" c="dimmed" mb="md">
        A dataset is an array of traces. Import a zip with <code>agent_traces.jsonl</code>, <code>trace_*.json</code> files or a{" "}
        <code>traces.jsonl</code> (PNG renders inside it are kept too). Importing into an existing name adds traces and keeps labels.
      </Text>
      {sets.length === 0 && (
        <Card withBorder>
          <Text>No datasets yet. Import a zip to start, for example <code>doubleread-trace-sample.zip</code>.</Text>
        </Card>
      )}
      <Stack gap="sm">
        {sets.map((d) => (
          <Card key={d.name} withBorder>
            <Group justify="space-between">
              <div>
                <Anchor fw={700} onClick={() => open(d.name)}>{d.name}</Anchor>
                <Text size="xs" c="dimmed">
                  {d.count} traces{d.source ? ` · from ${d.source}` : ""}{d.schema?.length ? ` · ${d.schema.join(", ")}` : ""}
                </Text>
              </div>
              <Group gap="md">
                <Text size="sm">{d.labeled} / {d.count} labeled · {d.pass} pass · {d.fail} fail · {d.defer} defer</Text>
                <Progress value={d.count ? (100 * d.labeled) / d.count : 0} w={140} />
                <Button size="xs" onClick={() => open(d.name)}>Open</Button>
                <Anchor size="sm" href={api.modelExportUrl(d.name, "json")}>JSON</Anchor>
                <Anchor size="sm" href={api.modelExportUrl(d.name, "csv")}>CSV</Anchor>
                <Button size="xs" variant="subtle" color="red" onClick={() => { setConfirm(d.name); setTyped(""); }}>Delete</Button>
              </Group>
            </Group>
            {confirm === d.name && (
              <Group mt="sm" gap="xs">
                <Text size="sm" c="red">Deletes its traces and everyone's labels. Type the name to confirm:</Text>
                <TextInput size="xs" value={typed} onChange={(e) => setTyped(e.target.value)} />
                <Button size="xs" color="red" disabled={typed !== d.name}
                  onClick={() => api.deleteDataset(d.name).then(() => { setConfirm(null); load(); })}>Delete dataset</Button>
                <Button size="xs" variant="default" onClick={() => setConfirm(null)}>Cancel</Button>
              </Group>
            )}
          </Card>
        ))}
      </Stack>
    </>
  );
}

export function IndexPage() {
  const search = useSearch({ from: "/" });
  return search.eval ? <DatasetPage key={search.eval} ev={search.eval} /> : <DatasetsHome />;
}

function DatasetPage({ ev }: { ev: string }) {
  const search = useSearch({ from: "/" });
  const [evals, setEvals] = useState<EvalInfo[]>([]);
  const [current, setCurrent] = useState<string | undefined>(ev);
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
  if (!evals.some((e) => e.name === current))
    return (
      <Card withBorder>
        <Title order={3}>Dataset “{current}” not found</Title>
        <Button mt="sm" variant="light" onClick={() => navigate({ to: "/", search: { eval: undefined, view: undefined } })}>← Datasets</Button>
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
          <Button variant="subtle" size="xs" onClick={() => navigate({ to: "/", search: { eval: undefined, view: undefined } })}>
            ← Datasets
          </Button>
          <Title order={2}>{current}</Title>
          <Text c="dimmed">{view === "groups" ? "groups" : "traces"}</Text>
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
          <Anchor href={api.modelExportUrl(current!, "json")} size="sm" title="one record per trace: brief, what the model declared, grader, your label, tags, notes, first failing step">
            Export JSON
          </Anchor>
          <Anchor href={api.modelExportUrl(current!, "csv")} size="sm" title="same records, flattened to CSV">
            Export CSV
          </Anchor>
          <Anchor href={api.exportUrl(current!, "export")} size="sm" title="every raw label field">
            Raw labels
          </Anchor>
          {hasGroups && (
            <Anchor href={api.exportUrl(current!, "export-groups")} size="sm">
              Export groups CSV
            </Anchor>
          )}
          <Anchor href={api.exportUrl(current!, "golden")} size="sm" title="must-pass / must-fail traces as JSONL with `expected`">
            Golden set
          </Anchor>
          <UploadButton label="Add traces" name={current} onDone={uploaded} />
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
