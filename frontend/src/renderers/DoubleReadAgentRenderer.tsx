// Renderer for `agent-trace/1` traces (eval "doubleread-agent"): the final poster, the grader verdict,
// then every message / tool call / eval step with its checks and the canvas as it looked after the call.
// Mirrors the reference trace_viewer.html; posters are drawn with the same v2 renderer as DoubleRead.
import { useEffect, useMemo, useRef, useState } from "react";
import { Accordion, Badge, Button, Collapse, Group, Paper, SimpleGrid, Stack, Text } from "@mantine/core";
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

// Text that starts collapsed when long; the first line stays visible. Only the ▸/▾ toggle folds it, so clicking or
// selecting inside the text (to comment on it) never collapses it.
function Folded({ text, label, limit = 240, open: initial = false }: { text: string; label?: string; limit?: number; open?: boolean }) {
  const [open, setOpen] = useState(initial);
  const long = text.length > limit || text.includes("\n");
  if (!long) return <Text size="xs" style={mono}>{label && <b>{label} </b>}{text}</Text>;
  return (
    <div>
      <Text size="xs" style={mono}>
        <span role="button" title={open ? "fold" : "show all"} onClick={() => setOpen((o) => !o)}
          style={{ cursor: "pointer", userSelect: "none", color: "var(--mantine-color-blue-6)" }}>
          {open ? "▾ " : "▸ "}
        </span>
        {label && <b>{label} </b>}{open ? text : `${text.split("\n")[0].slice(0, limit)}…`}
        {!open && (
          <span role="button" onClick={() => setOpen(true)} style={{ cursor: "pointer", userSelect: "none", color: "var(--mantine-color-blue-6)" }}> more</span>
        )}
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

// ---- Pipeline stages -------------------------------------------------------------------------------------
// Steps are grouped by the stage the harness recorded (state_after.stage on tool calls): Brief (system/user
// prompt) → Plan (model text before its first tool call) → Thumbnails → Masses → Develop → Submit → Grader.
// A message is filed with the next tool call's stage, since it explains what the model is about to do.
type StageKey = "brief" | "plan" | "thumbnails" | "masses" | "develop" | "submit" | "grader";
const STAGES: [StageKey, string][] = [
  ["brief", "Brief"], ["plan", "Plan"], ["thumbnails", "1. Thumbnails"], ["masses", "2. Masses"],
  ["develop", "3. Develop"], ["submit", "Submit"], ["grader", "Grader"],
];

const toolStage = (s: Step): StageKey | null => {
  if (s.kind === "eval") return "grader";
  if (s.kind !== "tool_call") return null;
  if (s.tool === "submit") return "submit";
  const st = (s.state_after?.stage ?? s.state_before?.stage) as string | undefined;
  return st === "thumbnails" || st === "masses" || st === "develop" ? st : st === "start" ? "thumbnails" : "develop";
};

export function splitStages(list: Step[]): Record<StageKey, Step[]> {
  const out = Object.fromEntries(STAGES.map(([k]) => [k, [] as Step[]])) as Record<StageKey, Step[]>;
  const firstTool = list.findIndex((s) => s.kind === "tool_call");
  let pending: Step[] = [];
  let last: StageKey = "plan";
  list.forEach((s, idx) => {
    if (s.kind === "message") {
      if (s.role === "system" || s.role === "user") { if (firstTool < 0 || idx < firstTool) { out.brief.push(s); return; } }
      if (firstTool < 0 || idx < firstTool) { out.plan.push(s); return; }
      pending.push(s);
      return;
    }
    const k = toolStage(s) ?? last;
    out[k].push(...pending, s);
    pending = [];
    last = k;
  });
  if (pending.length) out[last === "grader" ? "submit" : last].push(...pending);
  return out;
}

const lastScene = (steps: Step[]) => {
  for (let k = steps.length - 1; k >= 0; k--) {
    const s = steps[k];
    if (s.scene_after) return s.scene_after;
    if (s.scenes?.length) return s.scenes[s.scenes.length - 1];
  }
  return null;
};

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
const canvasOf = (s: Step): string | null => {
  if (s.kind !== "tool_call") return null;
  if (s.tool === "contact_sheet") return "contact sheet";
  return s.state_after?.active ?? s.state_before?.active ?? s.tool ?? "?";
};

function StageSummary({ k, steps, trace }: { k: StageKey; steps: Step[]; trace: RendererProps["trace"] }) {
  const calls = steps.filter((s) => s.kind === "tool_call");
  const failed = steps.filter((s) => s.kind !== "message" && s.pass === false).length;
  const o = trace.output ?? {};
  const g: any = trace.grader ?? {};
  const bits: string[] = [];
  if (k === "brief") bits.push(trace.input?.brief ? String(trace.input.brief).slice(0, 90) : `${steps.length} messages`);
  else if (k === "plan") bits.push(plural(steps.length, "message"));
  else if (k === "submit") {
    const a = calls.find((s) => s.tool === "submit")?.args ?? {};
    const shown = a.shown ?? o.shown, absent = a.absent ?? o.absent;
    bits.push(shown || absent ? `A: ${String(shown ?? "?").slice(0, 40)} · B: ${String(absent ?? "?").slice(0, 40)}` : (a.concepts ?? o.concepts ?? []).join(" + ") || "submitted");
  } else if (k === "grader") {
    bits.push(steps.map((s) => `${s.name} ${s.pass == null ? "pending" : s.pass ? "ok" : "fail"}`).join(" · "));
    bits.push(`verdict ${g.pass == null ? "pending" : g.pass ? "pass" : "fail"}`);
  } else {
    const canvases = [...new Set(calls.map((s) => s.state_after?.active).filter(Boolean))];
    bits.push(plural(calls.length, "call"));
    if (canvases.length) bits.push(`canvas ${canvases.join(", ")}`);
    const evals = [...new Set(calls.filter((s) => s.class === "evaluate").map((s) => s.tool))];
    if (evals.length) bits.push(`checks: ${evals.join(", ")}`);
  }
  const scene = k === "thumbnails" || k === "masses" || k === "develop" ? lastScene(steps) : null;
  return (
    <Group gap="xs" wrap="nowrap" style={{ flex: 1, minWidth: 0 }}>
      {scene && <SceneCanvas spec={scene} fit={32} delay={50} />}
      <Text size="xs" c="dimmed" truncate style={{ flex: 1, minWidth: 0 }}>{bits.join(" · ")}</Text>
      {failed > 0 && <Badge size="xs" color="red">{failed} failed</Badge>}
      {k === "grader" && g.pass != null && <Badge size="xs" color={g.pass ? "green" : "red"}>{g.pass ? "pass" : "fail"}</Badge>}
    </Group>
  );
}

// Thumbnails: one sub-accordion per canvas, then the contact sheet, then which canvas Masses was built from.
function ThumbnailsBody({ steps, masses, pivot }: { steps: Step[]; masses: Step[]; pivot: string[] }) {
  const groups: { id: string; steps: Step[] }[] = [];
  steps.forEach((s, idx) => {
    // A message belongs to the canvas of the next tool call (or the previous one at the end).
    let id = canvasOf(s);
    for (let j = idx + 1; !id && j < steps.length; j++) id = canvasOf(steps[j]);
    for (let j = idx - 1; !id && j >= 0; j--) id = canvasOf(steps[j]);
    id = id ?? "?";
    const g = groups[groups.length - 1];
    if (g && g.id === id) g.steps.push(s); else groups.push({ id, steps: [s] });
  });
  const first = masses.find((s) => s.tool === "canvas")?.args ?? {};
  const picked = first.from ?? (String(first.idea ?? "").match(/\b(?:from|for)\s+([A-Za-z]?\d+)/i)?.[1] ?? null);
  const [open, setOpen] = useState<string[]>(() => groups.flatMap((g, i) => (g.steps.some((s) => s.pass === false) ? [String(i)] : [])));
  return (
    <Stack gap="xs">
      {masses.length > 0 && (
        <Text size="xs"><b>Picked for masses:</b> {picked ?? "not stated"}{first.idea ? <Text span size="xs" c="dimmed"> · {String(first.idea).slice(0, 160)}</Text> : null}</Text>
      )}
      <Accordion multiple value={open} onChange={setOpen} variant="contained" chevronPosition="left">
        {groups.map((g, gi) => {
          const scene = lastScene(g.steps);
          const failed = g.steps.filter((s) => s.kind !== "message" && s.pass === false).length;
          const isPicked = picked && g.id.toLowerCase() === String(picked).toLowerCase();
          return (
            <Accordion.Item key={gi} value={String(gi)}>
              <Accordion.Control py={2}>
                <Group gap="xs" wrap="nowrap">
                  {scene && <SceneCanvas spec={scene} fit={28} delay={60 + gi * 10} />}
                  <Text size="xs" fw={600}>{g.id}</Text>
                  <Text size="xs" c="dimmed">{plural(g.steps.filter((s) => s.kind === "tool_call").length, "call")}</Text>
                  {isPicked && <Badge size="xs" color="blue">picked</Badge>}
                  {failed > 0 && <Badge size="xs" color="red">{failed} failed</Badge>}
                </Group>
              </Accordion.Control>
              <Accordion.Panel>
                {open.includes(String(gi)) && <StepList steps={g.steps} pivot={pivot} />}
              </Accordion.Panel>
            </Accordion.Item>
          );
        })}
      </Accordion>
    </Stack>
  );
}

function StepList({ steps, pivot }: { steps: Step[]; pivot: string[] }) {
  return <Stack gap="sm">{steps.map((s, k) => <StepRow key={s.i ?? k} step={s} pivot={pivot} delay={60 + k * 8} />)}</Stack>;
}

function GraderBody({ steps, trace, pivot }: { steps: Step[]; trace: RendererProps["trace"]; pivot: string[] }) {
  const o = trace.output ?? {};
  const bd: any = steps.find((s) => s.name === "blind_decode")?.result ?? {};
  const g: any = trace.grader ?? {};
  return (
    <Stack gap="sm">
      <StepList steps={steps} pivot={pivot} />
      <Group gap="xl" align="flex-start">
        <Stack gap={2}><Text size="xs" fw={600}>Decode, full image</Text><Decode d={bd.decode ?? o.decode} /></Stack>
        <Stack gap={2}><Text size="xs" fw={600}>Decode, A (pivot) removed</Text><Decode d={bd.ablate_decode ?? o.ablate_decode} /></Stack>
      </Group>
      <Text size="xs"><b>Verdict:</b> {g.pass == null ? "pending" : g.pass ? "pass" : "fail"}{g.detail ? ` · ${g.detail}` : ""}</Text>
    </Stack>
  );
}

function StageAccordion({ trace, list, pivot, all }: { trace: RendererProps["trace"]; list: Step[]; pivot: string[]; all: number }) {
  const by = useMemo(() => splitStages(list), [list]);
  const defaults = useMemo(() => {
    const bad = STAGES.filter(([k]) => by[k].some((s) => s.kind !== "message" && s.pass === false)).map(([k]) => k);
    if (bad.length) return [bad[0]];
    if (trace.grader?.pass === false && by.grader.length) return ["grader"];
    return [] as string[];
  }, [by, trace.grader?.pass]);
  const [open, setOpen] = useState<string[]>(defaults);
  useEffect(() => setOpen(defaults), [trace.id, defaults.join("|")]); // eslint-disable-line react-hooks/exhaustive-deps
  // S toggles every reached stage open / closed (all counts presses).
  useEffect(() => {
    if (!all) return;
    setOpen((cur) => (cur.length ? [] : STAGES.filter(([k]) => by[k].length).map(([k]) => k)));
  }, [all]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Accordion multiple value={open} onChange={setOpen} variant="separated" chevronPosition="left">
      {STAGES.map(([k, label]) => {
        const steps = by[k];
        const reached = steps.length > 0;
        const failed = steps.some((s) => s.kind !== "message" && s.pass === false);
        return (
          <Accordion.Item key={k} value={k} style={failed ? { borderColor: "var(--mantine-color-red-4)" } : undefined}>
            <Accordion.Control disabled={!reached} py={4}>
              <Group gap="sm" wrap="nowrap">
                <Text size="sm" fw={600} style={{ minWidth: 100 }}>{label}</Text>
                {reached ? <StageSummary k={k} steps={steps} trace={trace} /> : <Badge size="xs" variant="outline" color="gray">{k === "plan" ? "no plan text" : "not reached"}</Badge>}
              </Group>
            </Accordion.Control>
            <Accordion.Panel>
              {open.includes(k) && reached && (
                k === "thumbnails" ? <ThumbnailsBody steps={steps} masses={by.masses} pivot={pivot} />
                : k === "grader" ? <GraderBody steps={steps} trace={trace} pivot={pivot} />
                : <StepList steps={steps} pivot={pivot} />
              )}
            </Accordion.Panel>
          </Accordion.Item>
        );
      })}
    </Accordion>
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
  const [steps, setSteps] = useState(0);
  const [reveal, setReveal] = useState(false);
  useHotkeys([["m", () => setThumb((t) => !t)], ["s", () => setSteps((n) => n + 1)]]);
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
        <Text size="sm" fw={600}>Pipeline</Text>
        <Text size="xs" c="dimmed">{list.length} steps · {trace.meta?.n_tool_calls ?? list.filter((s) => s.kind === "tool_call").length} tool calls · S opens / closes all</Text>
        {failedAt >= 0 && <Text size="xs" c="red">first failed step: {list[failedAt].i}</Text>}
      </Group>
      {list.length ? <StageAccordion trace={trace} list={list} pivot={pivot} all={steps} /> : <Text size="xs" c="dimmed">no steps in this trace</Text>}
    </Stack>
  );
}
DoubleReadAgentRenderer.keys = [["M", "toggle thumbnail size"], ["S", "open / close all pipeline stages"]] as [string, string][];
