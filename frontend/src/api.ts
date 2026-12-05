// Small fetch helpers + types shared by the pages and renderers.
export interface Trace {
  id: string;
  eval: string;
  model?: string;
  condition?: string;
  summary?: string;
  input: any;
  output: any;
  grader?: { pass?: boolean | null; score?: any; threshold?: number; detail?: string } | null;
  meta?: Record<string, any>;
}

export interface Annotation {
  label: "" | "pass" | "fail" | "defer";
  tags: string[];
  notes: string;
  golden?: "" | "must_pass" | "must_fail";
  updated_at?: string;
}

export interface TraceRow {
  index: number;
  id: string;
  model?: string;
  condition?: string;
  meta: Record<string, any>;
  summary: string;
  grader_pass: boolean | null;
  label: Annotation["label"];
  tags: string[];
  has_notes: boolean;
  golden: string;
  experiment: string;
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

export const api = {
  evals: () => j<EvalInfo[]>(fetch("/api/evals")),
  traces: (ev: string) => j<TraceRow[]>(fetch(`/api/traces/${ev}`)),
  trace: (ev: string, id: string) =>
    j<{ trace: Trace; annotation: Annotation }>(fetch(`/api/traces/${ev}/${encodeURIComponent(id)}`)),
  save: (ev: string, id: string, a: Annotation) =>
    j(fetch(`/api/labels/${ev}/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label: a.label, tags: a.tags, notes: a.notes, golden: a.golden ?? "" }),
    })),
  tags: (ev: string) => j<string[]>(fetch(`/api/tags/${ev}`)),
  setTags: (ev: string, tags: string[]) =>
    j<string[]>(fetch(`/api/tags/${ev}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tags }),
    })),
  stats: (ev: string) => j<any>(fetch(`/api/stats/${ev}`)),
  experiments: (ev: string) => j<any[]>(fetch(`/api/experiments/${ev}`)),
  saveLearnings: (ev: string, exp: string, learnings: string) =>
    j(fetch(`/api/experiments/${ev}/${encodeURIComponent(exp)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ learnings }),
    })),
};

// Media paths in traces are relative to data/<eval>/
export const mediaUrl = (ev: string, p?: string | null) => (p ? `/media/${ev}/${p}` : undefined);
