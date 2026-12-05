import { useEffect, useState } from "react";
import { useNavigate, useParams } from "@tanstack/react-router";
import { Anchor, Button, Card, Group, Loader, SimpleGrid, Table, Text, Title } from "@mantine/core";
import { api } from "../api";

const pct = (x: number | null) => (x == null ? "n/a" : `${(100 * x).toFixed(0)}%`);

export function StatsPage() {
  const { evalName } = useParams({ from: "/stats/$evalName" });
  const navigate = useNavigate();
  const [s, setS] = useState<any>(null);
  useEffect(() => {
    api.stats(evalName).then(setS);
  }, [evalName]);
  if (!s) return <Loader />;
  const c = s.confusion;
  const open = (id: string) => navigate({ to: "/evaluate/$evalName/$traceId", params: { evalName, traceId: id } });

  return (
    <>
      <Group justify="space-between" mb="sm">
        <Title order={2}>Stats · {evalName}</Title>
        <Group>
          <Button variant="subtle" onClick={() => navigate({ to: "/", search: { eval: evalName } })}>← traces</Button>
          <Anchor href={`/api/export/${evalName}`} size="sm">Export CSV</Anchor>
        </Group>
      </Group>
      <SimpleGrid cols={{ base: 1, md: 3 }}>
        <Card withBorder>
          <Text fw={600}>Labels</Text>
          {Object.entries(s.counts).map(([k, v]) => (
            <Text key={k} size="sm">{k}: {String(v)}</Text>
          ))}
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
          <Text size="sm">Cohen's kappa: <b>{s.kappa == null ? "n/a" : s.kappa.toFixed(2)}</b></Text>
          <Text size="sm">grader catches failures (recall): {pct(s.grader_fail_recall)}</Text>
          <Text size="sm">grader's fails are real (precision): {pct(s.grader_fail_precision)}</Text>
        </Card>
        <Card withBorder>
          <Text fw={600} mb={4}>Confusion (rows = you, columns = grader)</Text>
          <Table withTableBorder>
            <Table.Thead>
              <Table.Tr><Table.Th></Table.Th><Table.Th>grader pass</Table.Th><Table.Th>grader fail</Table.Th></Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              <Table.Tr><Table.Th>you pass</Table.Th><Table.Td>{c.pass.pass}</Table.Td><Table.Td>{c.pass.fail}</Table.Td></Table.Tr>
              <Table.Tr><Table.Th>you fail</Table.Th><Table.Td>{c.fail.pass}</Table.Td><Table.Td>{c.fail.fail}</Table.Td></Table.Tr>
            </Table.Tbody>
          </Table>
        </Card>
      </SimpleGrid>
      <Card withBorder mt="md">
        <Text fw={600} mb={4}>Disagreements ({s.disagreements.length})</Text>
        <Table>
          <Table.Tbody>
            {s.disagreements.map((d: any) => (
              <Table.Tr key={d.id} style={{ cursor: "pointer" }} onClick={() => open(d.id)}>
                <Table.Td><code>{d.id}</code></Table.Td>
                <Table.Td>you: {d.human}</Table.Td>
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
