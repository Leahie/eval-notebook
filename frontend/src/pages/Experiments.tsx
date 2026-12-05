import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "@tanstack/react-router";
import { Badge, Button, Card, Group, Loader, Progress, Stack, Text, Textarea, Title } from "@mantine/core";
import { api } from "../api";

const pct = (a: number, b: number) => (b ? `${Math.round((100 * a) / b)}%` : "n/a");

function summary(evalName: string, e: any) {
  const tags = Object.entries(e.tags).sort((a: any, b: any) => b[1] - a[1]).map(([k, v]) => `${k} (${v})`).join(", ") || "none yet";
  return [
    `### ${evalName} / ${e.name}`,
    `- Reviewed ${e.labeled} of ${e.total}: ${e.pass} pass, ${e.fail} fail, ${e.defer} defer (human pass rate ${pct(e.pass, e.pass + e.fail)})`,
    `- Auto-grader pass rate: ${pct(e.grader_pass, e.grader_n)}`,
    `- Top failure modes: ${tags}`,
    `- Golden set: ${e.golden} traces marked must-pass/must-fail`,
    `- Learnings: ${e.learnings || "(none written)"}`,
  ].join("\n");
}

function ExperimentCard({ evalName, e }: { evalName: string; e: any }) {
  const [text, setText] = useState(e.learnings);
  const [saved, setSaved] = useState(e.learnings);
  const [copied, setCopied] = useState(false);
  const timer = useRef<number>();
  useEffect(() => {
    if (text === saved) return;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => api.saveLearnings(evalName, e.name, text).then(() => setSaved(text)), 700);
  }, [text]);
  const tags = Object.entries(e.tags).sort((a: any, b: any) => b[1] - a[1]);
  return (
    <Card withBorder>
      <Group justify="space-between">
        <Title order={4}>{e.name}</Title>
        <Button size="xs" variant="light" onClick={() => navigator.clipboard.writeText(summary(evalName, { ...e, learnings: text })).then(() => setCopied(true))}>
          {copied ? "Copied" : "Copy summary (Markdown)"}
        </Button>
      </Group>
      <Group gap="md" mt="xs">
        <Text size="sm">reviewed {e.labeled} / {e.total}</Text>
        <Progress value={e.total ? (100 * e.labeled) / e.total : 0} w={160} />
        <Text size="sm">human pass {pct(e.pass, e.pass + e.fail)} · grader pass {pct(e.grader_pass, e.grader_n)} · golden {e.golden}</Text>
      </Group>
      <Group gap={4} mt="xs">
        {tags.length === 0 && <Text size="xs" c="dimmed">no failure modes tagged yet</Text>}
        {tags.map(([k, v]) => <Badge key={k} variant="light" color="red">{k}: {String(v)}</Badge>)}
      </Group>
      <Textarea mt="sm" autosize minRows={3} label={`Learnings ${text === saved ? "" : "(saving…)"}`}
        placeholder="What did this experiment teach you? What changes for the next run?"
        value={text} onChange={(ev) => setText(ev.target.value)} />
    </Card>
  );
}

export function ExperimentsPage() {
  const { evalName } = useParams({ from: "/experiments/$evalName" });
  const navigate = useNavigate();
  const [exps, setExps] = useState<any[] | null>(null);
  useEffect(() => {
    api.experiments(evalName).then(setExps);
  }, [evalName]);
  if (!exps) return <Loader />;
  return (
    <>
      <Group justify="space-between" mb="sm">
        <Title order={2}>Experiments · {evalName}</Title>
        <Button variant="subtle" onClick={() => navigate({ to: "/", search: { eval: evalName } })}>← traces</Button>
      </Group>
      <Text size="sm" c="dimmed" mb="sm">
        Loop: review 25 to 50 traces (about 30 minutes), write what you learned here, copy the summary to share, change the setup, run again.
      </Text>
      <Stack>{exps.map((e) => <ExperimentCard key={e.name} evalName={evalName} e={e} />)}</Stack>
    </>
  );
}
