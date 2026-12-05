import { useEffect, useMemo, useRef, useState } from "react";
import { Badge, Group, Paper, SimpleGrid, Stack, Text } from "@mantine/core";
import { useHotkeys } from "@mantine/hooks";
import type { RendererProps } from ".";
import DR from "../lib/v2_render.js";

function dropPivot(spec: any, pivot: string[]) {
  const s = JSON.parse(JSON.stringify(spec));
  s.layers = (s.layers || []).filter((L: any) => !pivot.includes(L.id));
  for (const L of s.layers) {
    if (L.kind === "solids") {
      L.objects = (L.objects || []).filter((o: any) => !pivot.includes(o.id));
      if (L.ground?.decals) L.ground.decals = L.ground.decals.filter((d: any) => !pivot.includes(d.id));
    }
  }
  return s;
}

// Rendered pixels, keyed by the spec's JSON: each composition is raymarched once per page session.
type Rendered = { img: ImageData; W: number; H: number; errs: string[] };
const cache = new Map<string, Rendered>();
function renderCached(spec: any): Rendered {
  const key = JSON.stringify(spec);
  let r = cache.get(key);
  if (!r) {
    const cv = document.createElement("canvas");
    const out = DR.render(spec, cv);
    r = { img: cv.getContext("2d")!.getImageData(0, 0, out.W, out.H), W: out.W, H: out.H, errs: out.errs };
    cache.set(key, r);
  }
  return r;
}

// delay lets the page (and the first composition) paint before a slow render blocks the thread
function Composition({ spec, scale, delay = 0 }: { spec: any; scale: number; delay?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [errs, setErrs] = useState<string[]>([]);
  const [w, setW] = useState(0);
  const key = useMemo(() => JSON.stringify(spec), [spec]);
  useEffect(() => {
    let live = true;
    const draw = () => {
      if (!live || !ref.current) return;
      const r = renderCached(spec);
      ref.current.width = r.W; ref.current.height = r.H;
      ref.current.getContext("2d")!.putImageData(r.img, 0, 0);
      setErrs(r.errs);
      setW(r.W);
    };
    if (cache.has(key)) { draw(); return () => { live = false; }; }
    const t = setTimeout(draw, delay);
    return () => { live = false; clearTimeout(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return (
    <>
      <canvas ref={ref} style={{ width: w * scale || undefined, maxWidth: "100%", imageRendering: "pixelated", border: "1px solid #ddd", background: w ? undefined : "#f4f4f4", minHeight: w ? undefined : 120, minWidth: w ? undefined : 120 }} />
      {errs.length > 0 && <Text size="xs" c="red">{errs.join("; ")}</Text>}
    </>
  );
}

const Decode = ({ d }: { d: any }) =>
  d ? (
    <Group gap={4}>
      {Object.entries(d.answers ?? d).map(([k, v]) => (
        <Badge key={k} color={v ? "green" : "red"} variant="light">{k}: {String(v)}</Badge>
      ))}
    </Group>
  ) : (
    <Text size="xs" c="dimmed">no decode results in trace</Text>
  );

export function DoubleReadRenderer({ trace }: RendererProps) {
  const [thumb, setThumb] = useState(false);
  useHotkeys([["m", () => setThumb((t) => !t)]]);
  const o = trace.output ?? {};
  const pivot: string[] = o.pivot ?? [];
  const scale = thumb ? 0.35 : 2;
  const ablated = useMemo(() => (o.spec ? dropPivot(o.spec, pivot) : null), [o.spec, pivot.join("|")]);
  return (
    <Stack>
      <Text size="sm"><b>Brief:</b> {trace.input?.brief}</Text>
      <Group gap={4}>
        <Text size="sm"><b>Should read as:</b></Text>
        {(trace.input?.concepts ?? []).map((c: string) => <Badge key={c}>{c}</Badge>)}
        <Text size="xs" c="dimmed">· pivot: {pivot.join(", ")} · key M toggles thumbnail size</Text>
      </Group>
      <SimpleGrid cols={{ base: 1, lg: 2 }}>
        <Paper withBorder p="sm">
          <Text fw={600} size="sm" mb={4}>Composition</Text>
          {o.spec && <Composition spec={o.spec} scale={scale} delay={16} />}
          <Text size="xs" mt={4}>Blind decode:</Text>
          <Decode d={o.decode} />
        </Paper>
        <Paper withBorder p="sm">
          <Text fw={600} size="sm" mb={4}>Pivot removed (ablation)</Text>
          {ablated && <Composition spec={ablated} scale={scale} delay={60} />}
          <Text size="xs" mt={4}>Blind decode:</Text>
          <Decode d={o.ablate_decode} />
        </Paper>
      </SimpleGrid>
      {o.intention && <Text size="sm" c="dimmed"><b>Model's intention:</b> {o.intention}</Text>}
      {o.rarity && <Text size="sm"><b>Rarity:</b> {JSON.stringify(o.rarity)}</Text>}
    </Stack>
  );
}
DoubleReadRenderer.keys = [["M", "toggle thumbnail size"]] as [string, string][];
