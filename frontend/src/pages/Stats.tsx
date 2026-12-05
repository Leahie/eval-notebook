import { useEffect, useState } from "react";
import { useNavigate, useParams } from "@tanstack/react-router";
import { Anchor, Button, Card, Group, Loader, Select, SimpleGrid, Table, Text, Title } from "@mantine/core";
import { AnnotatorInfo, api } from "../api";
import { getAnnotator } from "../annotator";

const pct = (x: number | null) => (x == null ? "n/a" : `${(100 * x).toFixed(0)}%`);
const kap = (x: number | null) => (x == null ? "n/a" : x.toFixed(2));

export function StatsPage() {
  const { evalName } = useParams({ from: "/stats/$evalName" });
  const navigate = useNavigate();
  const me = getAnnotator() || "me";
  const [people, setPeople] = useState<AnnotatorInfo[]>([]);
  const [who, setWho] = useState(me);         // whose labels the cards show
  const [other, setOther] = useState<string | null>(null);  // compare against
  const [s, setS] = useState<any>(null);
  const [agr, setAgr] = useState<any>(null);

  useEffect(() => {
    api.annotators(evalName).then((p) => {
      const names = p.map((x) => x.name);
      setPeople(names.includes(me) ? p : [{ name: me, labeled: 0 }, ...p]);
      const second = names.find((n) => n !== me);
      if (second) setOther(second);
    });
  }, [evalName]);
  useEffect(() => {
    setS(null);
    api.stats(evalName, who).then(setS);
  }, [evalName, who]);
  useEffect(() => {
    if (other && other !== who) api.agreement(evalName, who, other).then(setAgr);
    else setAgr(null);
  }, [evalName, who, other]);

  if (!s) return <Loader />;
  const c = s.confusion;
  const open = (id: string) => navigate({ to: "/evaluate/$evalName/$traceId", params: { evalName, traceId: id } });
  const options = people.map((p) => ({ value: p.name, label: `${p.name} (${p.labeled} labeled)` }));
  const you = who === me ? "you" : who;

  return (
    <>
      <Group justify="space-between" mb="sm">
        <Group>
          <Title order={2}>Stats · {evalName}</Title>
          <Select size="xs" w={200} data={options} value={who} onChange={(v) => v && setWho(v)} allowDeselect={false}
            label={undefined} aria-label="annotator" />
        </Group>
        <Group>
          <Button variant="subtle" onClick={() => navigate({ to: "/", search: { eval: evalName, view: undefined } })}>← traces</Button>
          <Button variant="outline" onClick={() => navigate({ to: "/experiments/$evalName", params: { evalName } })}>Experiments</Button>
          <Anchor href={api.exportUrl(evalName, "export", who)} size="sm">Export CSV</Anchor>
          <Anchor href={api.exportUrl(evalName, "golden", who)} size="sm">Golden set</Anchor>
        </Group>
      </Group>
      <SimpleGrid cols={{ base: 1, md: 3 }}>
        <Card withBorder>
          <Text fw={600}>Labels ({you})</Text>
          {Object.entries(s.counts).map(([k, v]) => (
            <Text key={k} size="sm">{k}: {String(v)}</Text>
          ))}
          {s.golden && (
            <Text size="sm" mt={4}>golden set: ★ {s.golden.must_pass} must pass · {s.golden.must_fail} must fail</Text>
          )}
          <Text fw={600} mt="sm">Criteria</Text>
          {Object.keys(s.criteria ?? {}).length === 0 && <Text size="sm" c="dimmed">none judged yet</Text>}
          {Object.entries(s.criteria ?? {}).map(([k, v]: any) => (
            <Text key={k} size="sm">{k}: {v.yes} yes · {v.no} no</Text>
          ))}
          {s.pass_all?.judged > 0 && (
            <Text size="sm">pass all: <b>{s.pass_all.all_yes} / {s.pass_all.judged}</b> ({pct(s.pass_all.all_yes / s.pass_all.judged)})</Text>
          )}
          <Text fw={600} mt="sm">Tags</Text>
          {Object.keys(s.tags).length === 0 && <Text size="sm" c="dimmed">none yet</Text>}
          {Object.entries(s.tags).sort((a: any, b: any) => b[1] - a[1]).map(([k, v]) => (
            <Text key={k} size="sm">{k}: {String(v)}</Text>
          ))}
        </Card>
        <Card withBorder>
          <Text fw={600}>Human vs auto-grader</Text>
          <Text size="sm">compared: {s.compared} traces (pass/fail labels only)</Text>
          <Text size="sm">agreement: <b>{pct(s.agreement)}</b></Text>
          <Text size="sm">Cohen's kappa: <b>{kap(s.kappa)}</b></Text>
          <Text size="sm">grader catches failures (recall): {pct(s.grader_fail_recall)}</Text>
          <Text size="sm">grader's fails are real (precision): {pct(s.grader_fail_precision)}</Text>
        </Card>
        <Card withBorder>
          <Text fw={600} mb={4}>Confusion (rows = {you}, columns = grader)</Text>
          <Table withTableBorder>
            <Table.Thead>
              <Table.Tr><Table.Th></Table.Th><Table.Th>grader pass</Table.Th><Table.Th>grader fail</Table.Th></Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              <Table.Tr><Table.Th>{you} pass</Table.Th><Table.Td>{c.pass.pass}</Table.Td><Table.Td>{c.pass.fail}</Table.Td></Table.Tr>
              <Table.Tr><Table.Th>{you} fail</Table.Th><Table.Td>{c.fail.pass}</Table.Td><Table.Td>{c.fail.fail}</Table.Td></Table.Tr>
            </Table.Tbody>
          </Table>
        </Card>
      </SimpleGrid>

      <Card withBorder mt="md">
        <Group justify="space-between" mb={4}>
          <Text fw={600}>Inter-annotator agreement</Text>
          <Group gap="xs">
            <Text size="sm">{who} vs</Text>
            <Select size="xs" w={200} placeholder="pick a teammate" value={other}
              data={options.filter((o) => o.value !== who)} onChange={setOther} />
          </Group>
        </Group>
        {people.length < 2 && (
          <Text size="sm" c="dimmed">Only one annotator so far. When a teammate labels on this server their name appears here.</Text>
        )}
        {agr && (
          <>
            <Text size="sm">
              both labeled: {agr.both_labeled} traces · only {agr.a}: {agr.only_a} · only {agr.b}: {agr.only_b}
            </Text>
            <Text size="sm">
              pass/fail agreement: <b>{pct(agr.label.agreement)}</b> on {agr.label.n} traces · Cohen's kappa: <b>{kap(agr.label.kappa)}</b>
            </Text>
            {Object.entries(agr.criteria ?? {}).map(([k, v]: any) => (
              <Text key={k} size="sm">{k}: {pct(v.agreement)} agreement on {v.n} · kappa {kap(v.kappa)}</Text>
            ))}
            {agr.disagreements.length > 0 && (
              <Table mt="xs">
                <Table.Thead>
                  <Table.Tr><Table.Th>trace</Table.Th><Table.Th>{agr.a}</Table.Th><Table.Th>{agr.b}</Table.Th><Table.Th>notes</Table.Th></Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {agr.disagreements.map((d: any) => (
                    <Table.Tr key={d.id} style={{ cursor: "pointer" }} onClick={() => open(d.id)}>
                      <Table.Td><code>{d.id}</code></Table.Td>
                      <Table.Td>{d[agr.a]}</Table.Td>
                      <Table.Td>{d[agr.b]}</Table.Td>
                      <Table.Td><Text size="sm" lineClamp={1}>{[d.notes_a, d.notes_b].filter(Boolean).join(" / ")}</Text></Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            )}
          </>
        )}
      </Card>

      {s.groups?.total > 0 && (
        <Card withBorder mt="md">
          <Text fw={600}>Groups (outputs per prompt)</Text>
          <Text size="sm">graded: {s.groups.graded} / {s.groups.total}</Text>
          {Object.keys(s.groups.criteria ?? {}).length === 0 && <Text size="sm" c="dimmed">no group rubric judged yet</Text>}
          {Object.entries(s.groups.criteria ?? {}).map(([k, v]: any) => (
            <Text key={k} size="sm">{k}: {v.yes} yes · {v.no} no</Text>
          ))}
          {s.groups.pass_all?.judged > 0 && (
            <Text size="sm">pass all: <b>{s.groups.pass_all.all_yes} / {s.groups.pass_all.judged}</b> ({pct(s.groups.pass_all.all_yes / s.groups.pass_all.judged)})</Text>
          )}
          <Anchor href={api.exportUrl(evalName, "export-groups", who)} size="sm">Export groups CSV</Anchor>
        </Card>
      )}
      <Card withBorder mt="md">
        <Text fw={600} mb={4}>Disagreements with the grader ({s.disagreements.length})</Text>
        <Table>
          <Table.Tbody>
            {s.disagreements.map((d: any) => (
              <Table.Tr key={d.id} style={{ cursor: "pointer" }} onClick={() => open(d.id)}>
                <Table.Td><code>{d.id}</code></Table.Td>
                <Table.Td>{you}: {d.human}</Table.Td>
                <Table.Td>grader: {d.grader}</Table.Td>
                <Table.Td><Text size="sm" lineClamp={1}>{d.notes}</Text></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Card>
    </>
  );
}
