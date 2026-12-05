// Small fetch helpers + types shared by the pages and renderers.
import { getAnnotator } from "./annotator";
export interface Trace {
  id: string;
  eval: string;
  model?: string;
  condition?: string;
  experiment?: string;   // generation run name; ids look like "<experiment>:<id>"
  group?: string;
  summary?: string;
  input: any;
  output: any;
  grader?: { pass?: boolean | null; score?: any; threshold?: number; detail?: string; first_failure?: any } | null;
  meta?: Record<string, any>;
  steps?: any[];         // agent traces (eval "doubleread-agent"): messages, tool calls and eval steps
}

export type Golden = "" | "must_pass" | "must_fail";

export interface Annotation {
  label: "" | "pass" | "fail" | "defer";
  tags: string[];
  notes: string;
  spatial_notes: SpatialNote[];
  line_notes: LineNote[];   // comments on lines of the raw trace JSON
  text_notes?: TextNote[];  // highlighted passages of the rendered trace with a comment
  visual_annotations: VisualAnnotations;
  golden: Golden;   // golden-set mark for evaluator regression checks
  updated_at?: string;
}

export interface Experiment {
  id: string;
  name: string;
  date: string;
  hypothesis: string;
  learnings: string;
  next: string;
}

// Per generation run (trace `experiment`) counts, for comparing runs side by side.
export interface ExperimentRun {
  name: string;
  total: number;
  labeled: number;
  pass: number;
  fail: number;
  defer: number;
  grader_pass: number;
  grader_n: number;
  golden: number;
  tags: Record<string, number>;
}

// Binary per-criterion checks, keyed by criterion id (see CRITERIA in pages/EvalDetails.tsx).
// true = yes, false = no, null/missing = not judged yet.
export type VisualAnnotations = Record<string, boolean | null>;

// A highlighted passage: `anchor` is the data-anchor of the element the selection was in ("step:12", "trace"),
// `quote` the selected text. The highlight is re-found by searching the quote inside the anchor.
export interface TextNote {
  id: string;
  anchor: string;
  quote: string;
  note: string;
}

export interface SpatialNote {
  id: string;
  target: "composition" | "ablation";
  x: number;
  y: number;
  note: string;
}

export interface LineNote {
  line: number;   // 0-based line in JSON.stringify(trace, null, 2)
  text: string;   // that line's text when the comment was written
  note: string;
}

// A teammate's label on the same trace (everyone's rows are kept separately, keyed by annotator).
export interface OtherLabel {
  label: "pass" | "fail" | "defer";
  tags: string[];
  notes: string;
  visual_annotations: VisualAnnotations;
  golden: Golden;
}

export interface TraceRow {
  others: Record<string, OtherLabel["label"]>;   // annotator -> label, for everyone else who labeled it
  index: number;
  id: string;
  model?: string;
  condition?: string;
  experiment?: string | null;
  group: string | null;
  meta: Record<string, any>;
  summary: string;
  golden: Golden;
  grader_pass: boolean | null;
  label: Annotation["label"];
  tags: string[];
  visual_annotations: VisualAnnotations;
  has_notes: boolean;
}

// A group = the N outputs generated for one prompt, graded together (variety, best pick).
export interface GroupAnnotation {
  criteria: VisualAnnotations;
  best: string | null;
  notes: string;
  updated_at?: string;
}

export interface GroupTraceRow {
  id: string;
  model?: string;
  condition?: string;
  grader_pass: boolean | null;
  label: Annotation["label"];
  tags: string[];
  visual_annotations: VisualAnnotations;
}

export interface GroupRow {
  index: number;
  id: string;
  summary: string;
  traces: GroupTraceRow[];
  criteria: VisualAnnotations;
  best: string | null;
  has_notes: boolean;
  graded: boolean;
}

export interface GroupDetail {
  id: string;
  traces: { trace: Trace; annotation: Annotation }[];
  annotation: GroupAnnotation;
}

export interface EvalInfo {
  name: string;
  count: number;
  labeled: number;
}

async function j<T>(res: Promise<Response>): Promise<T> {
  const r = await res;
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

// Every request carries the annotator name (see annotator.ts) as ?annotator=; writes also put it in the body.
const who = () => getAnnotator() || "me";
const u = (path: string) => `${path}${path.includes("?") ? "&" : "?"}annotator=${encodeURIComponent(who())}`;
const put = (path: string, body: object) =>
  fetch(u(path), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...body, annotator: who() }),
  });

export interface AnnotatorInfo {
  name: string;
  labeled: number;
}

export interface UploadResult {
  name: string;
  added: number;
  updated: number;
  total: number;
  groups: number;
  renders?: number;
}

export interface DatasetInfo extends EvalInfo {
  pass: number;
  fail: number;
  defer: number;
  created_at?: string | null;
  schema: string[];
  source?: string | null;
}

export const api = {
  evals: () => j<EvalInfo[]>(fetch(u("/api/evals"))),
  datasets: () => j<DatasetInfo[]>(fetch(u("/api/datasets"))),
  deleteDataset: (ev: string) => j(fetch(`/api/datasets/${encodeURIComponent(ev)}`, { method: "DELETE" })),
  // One record per trace with the human labels next to what the model did: easy for a model to read.
  modelExportUrl: (ev: string, format: "json" | "csv") =>
    `/api/export-model/${ev}?format=${format}&annotator=${encodeURIComponent(who())}`,
  // a zip (agent_traces.jsonl / trace .json files) or a bare .jsonl; the eval name defaults to the traces' `eval`
  upload: (file: File, name = "") =>
    j<UploadResult>(fetch(u(`/api/upload?filename=${encodeURIComponent(file.name)}&name=${encodeURIComponent(name)}`), {
      method: "POST",
      body: file,
    })),
  traces: (ev: string) => j<TraceRow[]>(fetch(u(`/api/traces/${ev}`))),
  trace: (ev: string, id: string) =>
    j<{ trace: Trace; annotation: Annotation; group: string | null; siblings: string[]; others: Record<string, OtherLabel> }>(
      fetch(u(`/api/traces/${ev}/${encodeURIComponent(id)}`))
    ),
  groups: (ev: string) => j<GroupRow[]>(fetch(u(`/api/groups/${ev}`))),
  group: (ev: string, id: string) => j<GroupDetail>(fetch(u(`/api/groups/${ev}/${encodeURIComponent(id)}`))),
  saveGroup: (ev: string, id: string, a: GroupAnnotation) =>
    j(put(`/api/group-labels/${ev}/${encodeURIComponent(id)}`, { criteria: a.criteria, best: a.best, notes: a.notes })),
  save: (ev: string, id: string, a: Annotation) =>
    j(put(`/api/labels/${ev}/${encodeURIComponent(id)}`, {
      label: a.label,
      tags: a.tags,
      notes: a.notes,
      spatial_notes: a.spatial_notes,
      line_notes: a.line_notes ?? [],
      text_notes: a.text_notes ?? [],
      visual_annotations: a.visual_annotations,
      golden: a.golden ?? "",
    })),
  experiments: (ev: string) => j<Experiment[]>(fetch(`/api/experiments/${ev}`)),
  setExperiments: (ev: string, experiments: Experiment[]) =>
    j<Experiment[]>(fetch(`/api/experiments/${ev}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ experiments }),
    })),
  experimentRuns: (ev: string) => j<ExperimentRun[]>(fetch(u(`/api/experiment-runs/${ev}`))),
  summary: async (ev: string) => {
    const r = await fetch(u(`/api/summary/${ev}`));
    if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
    return r.text();
  },
  tags: (ev: string) => j<string[]>(fetch(`/api/tags/${ev}`)),
  setTags: (ev: string, tags: string[]) =>
    j<string[]>(fetch(`/api/tags/${ev}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tags }),
    })),
  // Stats and exports take an explicit annotator so you can look at a teammate's numbers.
  stats: (ev: string, annotator?: string) =>
    j<any>(fetch(`/api/stats/${ev}?annotator=${encodeURIComponent(annotator ?? who())}`)),
  annotators: (ev: string) => j<AnnotatorInfo[]>(fetch(`/api/annotators/${ev}`)),
  agreement: (ev: string, a: string, b: string) =>
    j<any>(fetch(`/api/agreement/${ev}?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`)),
  exportUrl: (ev: string, kind: "export" | "export-groups" | "golden", annotator?: string) =>
    `/api/${kind}/${ev}?annotator=${encodeURIComponent(annotator ?? who())}`,
};

// Media paths in traces are relative to data/<eval>/
export const mediaUrl = (ev: string, p?: string | null) => (p ? `/media/${ev}/${p}` : undefined);
