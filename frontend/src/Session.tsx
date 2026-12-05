import { useEffect, useState } from "react";
import { Button, Group, Progress, Text, Tooltip } from "@mantine/core";
import { getAnnotator } from "./annotator";

// Session goal and timer (FAQ: about 30 minutes, 25 to 50 outputs, then write down learnings).
// Stored in localStorage per eval so it survives reloads; nothing goes to the backend.
interface Session {
  startedAt: number;     // ms epoch
  startLabeled: number;  // labeled count when the session started
  goal: number;          // traces to label this session
  minutes: number;
}
const DEFAULT = { goal: 30, minutes: 30 };
const key = (ev: string) => `session:${getAnnotator() || "me"}:${ev}`;

function load(ev: string): Session | null {
  try {
    const raw = localStorage.getItem(key(ev));
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

export function SessionBar({ evalName, labeled }: { evalName: string; labeled: number }) {
  const [s, setS] = useState<Session | null>(() => load(evalName));
  const [, tick] = useState(0);
  useEffect(() => setS(load(evalName)), [evalName]);
  useEffect(() => {
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, []);

  const start = () => {
    const next: Session = { startedAt: Date.now(), startLabeled: labeled, ...DEFAULT };
    localStorage.setItem(key(evalName), JSON.stringify(next));
    setS(next);
  };
  const stop = () => {
    localStorage.removeItem(key(evalName));
    setS(null);
  };

  if (!s)
    return (
      <Tooltip label="Start a 30-minute session with a 30-trace goal">
        <Button size="xs" variant="light" onClick={start}>Start session</Button>
      </Tooltip>
    );

  const done = Math.max(0, labeled - s.startLabeled);
  const leftMs = s.startedAt + s.minutes * 60_000 - Date.now();
  const over = leftMs <= 0;
  const mm = Math.floor(Math.abs(leftMs) / 60_000);
  const ss = Math.floor((Math.abs(leftMs) % 60_000) / 1000).toString().padStart(2, "0");
  const reached = done >= s.goal;
  return (
    <Group gap="xs">
      <Text size="sm" fw={reached ? 700 : 400} c={reached ? "green" : undefined}>
        Session {done} / {s.goal}
      </Text>
      <Progress value={Math.min(100, (100 * done) / s.goal)} w={120} color={reached ? "green" : "blue"} />
      <Text size="sm" c={over ? "red" : "dimmed"} ff="monospace">
        {over ? "+" : ""}{mm}:{ss}
      </Text>
      {(reached || over) && <Text size="xs" c="dimmed">write up learnings →</Text>}
      <Button size="compact-xs" variant="subtle" onClick={stop}>end</Button>
    </Group>
  );
}
