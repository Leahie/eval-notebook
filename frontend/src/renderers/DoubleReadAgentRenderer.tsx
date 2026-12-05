// Renderer for `agent-trace/1` traces (eval "doubleread-agent"): the final poster, the grader verdict,
// then every message / tool call / eval step with its checks and the canvas as it looked after the call.
// Mirrors the reference trace_viewer.html; posters are drawn with the same v2 renderer as DoubleRead.
import { useEffect, useMemo, useRef, useState } from "react";
import { Badge, Button, Collapse, Group, Paper, SimpleGrid, Stack, Text } from "@mantine/core";
import { useHotkeys } from "@mantine/hooks";
import type { PreviewProps, RendererProps } from ".";
import { Composition, Decode, dropPivot, renderCached } from "./DoubleReadRenderer";

type Check = { name: string; group: string; pass: boolean | null; detail?: string };
type Step = {
  i: number;
  kind: "message" | "tool_call" | "eval";
  role?: string;
  text?: string;
  tool?: string;
  class?: string;
  args?: any;
  result?: { ok?: boolean; text?: string; image?: string | null } | any;
  state_before?: any;
  state_after?: any;
  checks?: Check[];
  pass?: boolean | null;
  scene_after?: any;
  scenes?: any[];
  name?: string;
};

const mono = { fontFamily: "var(--mantine-font-family-monospace)", fontSize: 11, whiteSpace: "pre-wrap" } as const;

// One scene drawn so its longer side is `fit` CSS pixels. Renders are cached per spec JSON (see DoubleReadRenderer).
function SceneCanvas({ spec, fit, delay = 0, title }: { spec: any; fit: number; delay?: number; title?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [dim, setDim] = useState<{ W: number; H: number } | null>(null);
  const key = useMemo(() => JSON.stringify(spec), [spec]);
  useEffect(() => {
    let live = true;
    const draw = () => {
      if (!live || !ref.current) return;
      const r = renderCached(spec);
      ref.current.width = r.W; ref.current.height = r.H;
      ref.current.getContext("2d")!.putImageData(r.img, 0, 0);
      setDim({ W: r.W, H: r.H });
    };
    const t = setTimeout(draw, delay);
    return () => { live = false; clearTimeout(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const scale = dim ? fit / Math.max(dim.W, dim.H) : 1;
  return (
    <canvas
      ref={ref}
      title={title}
      style={{ display: "block", width: dim ? dim.W * scale : fit, height: dim ? dim.H * scale : undefined,
        imageRendering: "pixelated", border: "1px solid #ddd", background: dim ? undefined : "#f4f4f4", minHeight: dim ? undefined : 40 }}
    />
  );
}

const checkColor = (c: Check) => (c.pass === null || c.pass === undefined ? "gray" : c.pass ? "green" : c.group === "design" ? "yellow" : "red");

const Checks = ({ checks }: { checks?: Check[] }) =>
  checks?.length ? (
    <Group gap={3}>
      {checks.map((c, i) => (
        <Badge key={i} size="xs" variant="light" color={checkColor(c)} style={{ textTransform: "none" }}
          title={`${c.group}: ${c.detail ?? ""}`}>
          {c.name}{c.pass === null || c.pass === undefined ? " ?" : c.pass ? "" : " ✗"}
        </Badge>
      ))}
    </Group>
  ) : null;

const PassChip = ({ pass }: { pass: boolean | null | undefined }) => (
  <Badge size="xs" color={pass === null || pass === undefined ? "gray" : pass ? "green" : "red"}>
    {pass === null || pass === undefined ? "pending" : pass ? "ok" : "fail"}
  </Badge>
);

// Text that starts collapsed when long; the first line stays visible.
function Folded({ text, label, limit = 240, open: initial = false }: { text: string; label?: string; limit?: number; open?: boolean }) {
  const [open, setOpen] = useState(initial);
  const long = text.length > limit || text.includes("\n");
  if (!long) return <Text size="xs" style={mono}>{label && <b>{label} </b>}{text}</Text>;
  return (
    <div>
      <Text size="xs" style={{ ...mono, cursor: "pointer" }} onClick={() => setOpen((o) => !o)}>
        {open ? "▾" : "▸"} {label && <b>{label} </b>}{open ? text : `${text.split("\n")[0].slice(0, limit)}…`}
      </Text>
    </div>
  );
}

const stageOf = (s: any) => (s ? `${s.stage ?? "?"}${s.active ? ` · ${s.active}` : ""}` : "?");

function ToolStep({ step, pivot, delay }: { step: Step; pivot: string[]; delay: number }) {
  const [args, setArgs] = useState(false);
  const r = step.result ?? {};
  const changedState = step.state_before && step.state_after && JSON.stringify(step.state_before) !== JSON.stringify(step.state_after);
  const scene = step.scene_after;
  const isPivotTest = step.tool === "pivot_test" && scene;
  const testPivot: string[] = step.args?.pivot ?? pivot;
  return (
    <Stack gap={4}>
      <Group gap={6}>
        <Text size="sm" fw={600}>{step.tool}</Text>
        <Badge size="xs" variant="outline" color={step.class === "build" ? "blue" : step.class === "terminal" ? "grape" : "teal"}>{step.class}</Badge>
        <PassChip pass={step.pass} />
        {changedState && (
          <Text size="xs" c="dimmed">{stageOf(step.state_before)} → {stageOf(step.state_after)}</Text>
        )}
        <Text size="xs" c="dimmed" style={{ cursor: "pointer" }} onClick={() => setArgs((a) => !a)}>{args ? "hide args" : "args"}</Text>
      </Group>
      <Collapse in={args}>
        <Text size="xs" style={mono}>{JSON.stringify(step.args ?? {}, null, 1)}</Text>
      </Collapse>
      <Checks checks={step.checks} />
      {r.text && <Folded text={String(r.text)} label={r.ok === false ? "error:" : undefined} />}
      {step.scenes && (
        <Group gap={6} align="flex-end">
          {step.scenes.map((sc: any, k: number) => (
            <Stack key={k} gap={1} align="center">
              <SceneCanvas spec={sc} fit={96} delay={delay + k * 10} title={sc.idea} />
              <Text size="xs" c="dimmed">{sc.id}</Text>
            </Stack>
          ))}
        </Group>
      )}
      {isPivotTest && (
        <Group gap="md" align="flex-end">
          <Stack gap={1} align="center"><SceneCanvas spec={scene} fit={200} delay={delay} /><Text size="xs" c="dimmed">full</Text></Stack>
          <Stack gap={1} align="center">
            <SceneCanvas spec={dropPivot(scene, testPivot)} fit={200} delay={delay + 20} />
            <Text size="xs" c="dimmed">pivot removed: {testPivot.join(", ")}</Text>
          </Stack>
          <Stack gap={1} align="center"><SceneCanvas spec={scene} fit={48} delay={delay + 40} /><Text size="xs" c="dimmed">48 px</Text></Stack>
        </Group>
      )}
      {scene && !isPivotTest && (
        <SceneCanvas spec={scene} fit={step.class === "build" ? 72 : step.tool === "stamp" ? 48 : 200} delay={delay} title={`${scene.id ?? ""} after ${step.tool}`} />
      )}
    </Stack>
  );
}

function StepRow({ step, pivot, delay }: { step: Step; pivot: string[]; delay: number }) {
  const bad = step.kind !== "message" && step.pass === false;
  return (
    <Group gap="sm" align="flex-start" wrap="nowrap" data-anchor={`step:${step.i}`}
      style={{ borderLeft: `3px solid ${bad ? "var(--mantine-color-red-5)" : "var(--mantine-color-gray-3)"}`, paddingLeft: 8 }}>
      <Text size="xs" c="dimmed" style={{ minWidth: 24, textAlign: "right" }}>{step.i}</Text>
      <div style={{ flex: 1, minWidth: 0 }}>
        {step.kind === "message" && (
          <Stack gap={2}>
            <Badge size="xs" variant="light" color={step.role === "assistant" ? "blue" : step.role === "reasoning" ? "violet" : "gray"}>{step.role}</Badge>
            <Folded text={step.text ?? ""} limit={step.role === "system" ? 120 : 400} open={step.role === "assistant"} />
          </Stack>
        )}
        {step.kind === "tool_call" && <ToolStep step={step} pivot={pivot} delay={delay} />}
        {step.kind === "eval" && (
          <Stack gap={4}>
            <Group gap={6}>
              <Text size="sm" fw={600}>eval · {step.name}</Text>
              <PassChip pass={step.pass} />
            </Group>
            <Checks checks={step.checks} />
            {step.result && <Folded text={JSON.stringify(step.result)} limit={160} />}
          </Stack>
        )}
      </div>
    </Group>
  );
}

function GraderStrip({ trace }: { trace: RendererProps["trace"] }) {
  const g: any = trace.grader ?? {};
  const sc: any = g.score ?? {};
  const m: any = trace.meta ?? {};
  const ff = g.first_failure;
  return (
    <Group gap="xs">
      <Badge color={g.pass == null ? "gray" : g.pass ? "green" : "red"}>end to end: {g.pass == null ? "pending" : g.pass ? "pass" : "fail"}</Badge>
      <Badge variant="light" color={sc.steps_failed ? "red" : "green"}>calls {sc.steps_passed ?? "?"} ok / {sc.steps_failed ?? 0} failed</Badge>
      {!!sc.design_warnings && <Badge variant="light" color="yellow">{sc.design_warnings} design warnings</Badge>}
      <Badge variant="light" color="gray">
        {[m.build_calls != null && `${m.build_calls} build`, m.evaluate_calls != null && `${m.evaluate_calls} evaluate`,
          m.renders != null && `${m.renders} renders`, m.n_tool_calls != null && `${m.n_tool_calls} calls`].filter(Boolean).slice(0, 3).join(" · ") || "no counts"}
      </Badge>
      {m.submitted === false && <Badge color="red" variant="light">never submitted</Badge>}
      {ff && (
        <Badge color="red" variant="outline" style={{ textTransform: "none" }} title={JSON.stringify(ff.checks ?? [])}>
          first failure: step {ff.step}{ff.at ? ` (${ff.at})` : ""}
        </Badge>
      )}
      {g.detail && <Text size="xs" c="dimmed">{g.detail}</Text>}
    </Group>
  );
}

export function DoubleReadAgentPreview({ trace }: PreviewProps) {
  const o = trace.output ?? {};
  const g: any = trace.grader ?? {};
  return (
    <Stack gap={4}>
      {o.spec ? <SceneCanvas spec={o.spec} fit={220} delay={30} /> : <Text size="xs" c="red">no submitted poster</Text>}
      <Group gap={4}>
        <PassChip pass={g.pass} />
        <Text size="xs" c="dimmed">{trace.meta?.n_tool_calls ?? "?"} calls · {g.score?.steps_failed ?? 0} failed</Text>
      </Group>
      {o.intention && <Text size="xs" c="dimmed" lineClamp={3}>{o.intention}</Text>}
    </Stack>
  );
}

export function DoubleReadAgentRenderer({ trace, spatialNotes, onSpatialNotesChange }: RendererProps) {
  const [thumb, setThumb] = useState(false);
  const [steps, setSteps] = useState(true);
  const [reveal, setReveal] = useState(false);
  useHotkeys([["m", () => setThumb((t) => !t)], ["s", () => setSteps((s) => !s)]]);
  useEffect(() => setReveal(false), [trace.id]);
  const inp = trace.input ?? {};
  const o = trace.output ?? {};
  const pivot: string[] = o.pivot ?? [];
  const scale = thumb ? 0.35 : 2;
  const ablated = useMemo(() => (o.spec ? dropPivot(o.spec, pivot) : null), [o.spec, pivot.join("|")]);
  const list: Step[] = trace.steps ?? [];
  const failedAt = list.findIndex((s) => s.kind !== "message" && s.pass === false);

  return (
    <Stack>
      <Text size="sm"><b>Brief:</b> {inp.brief} {inp.brief_id && <Text span size="xs" c="dimmed">({inp.brief_id})</Text>}</Text>
      <Group gap={4}>
        <Text size="sm"><b>Model says it reads as:</b></Text>
        {(o.concepts ?? inp.concepts ?? []).map((c: string) => <Badge key={c}>{c}</Badge>)}
        <Text size="xs" c="dimmed">· pivot: {pivot.length ? pivot.join(", ") : "none"} · {inp.toolset ?? inp.system_prompt} · M thumbnail · S steps</Text>
      </Group>
      <GraderStrip trace={trace} />
      {o.spec ? (
        <SimpleGrid cols={{ base: 1, lg: 2 }}>
          <Paper withBorder p="sm">
            <Text fw={600} size="sm" mb={4}>Submitted poster</Text>
            <Composition spec={o.spec} scale={scale} delay={16} target="composition" spatialNotes={spatialNotes} onSpatialNotesChange={onSpatialNotesChange} />
            <Text size="xs" mt={4}>Blind decode:</Text>
            <Decode d={o.decode} />
          </Paper>
          <Paper withBorder p="sm">
            <Text fw={600} size="sm" mb={4}>Pivot removed (ablation)</Text>
            {ablated && <Composition spec={ablated} scale={scale} delay={60} target="ablation" spatialNotes={spatialNotes} onSpatialNotesChange={onSpatialNotesChange} />}
            <Text size="xs" mt={4}>Blind decode:</Text>
            <Decode d={o.ablate_decode} />
          </Paper>
        </SimpleGrid>
      ) : (
        <Paper withBorder p="sm"><Text size="sm" c="red">No poster was submitted.</Text></Paper>
      )}
      {o.intention && <Text size="sm" c="dimmed"><b>Model's intention:</b> {o.intention}</Text>}
      {o.why && <Text size="sm" c="dimmed"><b>Why:</b> {o.why}</Text>}
      {inp.reference && (
        <Paper withBorder p="xs">
          <Group gap="xs">
            <Button size="compact-xs" variant={reveal ? "light" : "outline"} onClick={() => setReveal((r) => !r)}>
              {reveal ? "hide" : "reveal"} reference answer
            </Button>
            <Text size="xs" c="dimmed">hidden ground truth the model never saw. Label first, then peek.</Text>
          </Group>
          <Collapse in={reveal}>
            <Text size="sm" mt={4}>
              <b>shown:</b> {inp.reference.shown} · <b>absent:</b> {inp.reference.absent} · <b>message:</b> {inp.reference.message}
              {inp.provenance && <Text span size="xs" c="dimmed"> · {inp.provenance.dataset} {inp.provenance.image_id}</Text>}
            </Text>
          </Collapse>
        </Paper>
      )}

      <Group gap="xs">
        <Button size="compact-xs" variant="subtle" onClick={() => setSteps((s) => !s)}>
          {steps ? "▾" : "▸"} {list.length} steps · {trace.meta?.n_tool_calls ?? list.filter((s) => s.kind === "tool_call").length} tool calls
        </Button>
        {failedAt >= 0 && <Text size="xs" c="red">first failed step: {list[failedAt].i}</Text>}
      </Group>
      <Collapse in={steps}>
        <Stack gap="sm">
          {list.map((s, k) => <StepRow key={s.i ?? k} step={s} pivot={pivot} delay={100 + k * 8} />)}
        </Stack>
      </Collapse>
    </Stack>
  );
}
DoubleReadAgentRenderer.keys = [["M", "toggle thumbnail size"], ["S", "collapse / expand the step timeline"]] as [string, string][];
