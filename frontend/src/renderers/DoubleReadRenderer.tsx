import { useEffect, useMemo, useRef, useState } from "react";
import { ActionIcon, Badge, Group, Paper, SimpleGrid, Stack, Text, TextInput } from "@mantine/core";
import { useHotkeys } from "@mantine/hooks";
import type { PreviewProps, RendererProps } from ".";
import type { SpatialNote } from "../api";
import DR from "../lib/v2_render.js";

export function dropPivot(spec: any, pivot: string[]) {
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
export function renderCached(spec: any): Rendered {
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

// Just the composition pixels, no pins: used to show a group's outputs side by side.
function PlainCanvas({ spec, scale, delay = 0 }: { spec: any; scale: number; delay?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [w, setW] = useState(0);
  const key = useMemo(() => JSON.stringify(spec), [spec]);
  useEffect(() => {
    let live = true;
    const draw = () => {
      if (!live || !ref.current) return;
      const r = renderCached(spec);
      ref.current.width = r.W; ref.current.height = r.H;
      ref.current.getContext("2d")!.putImageData(r.img, 0, 0);
      setW(r.W);
    };
    const t = setTimeout(draw, cache.has(key) ? 0 : delay);
    return () => { live = false; clearTimeout(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return (
    <canvas
      ref={ref}
      style={{ display: "block", width: w * scale || undefined, maxWidth: "100%", imageRendering: "pixelated",
        border: "1px solid #ddd", background: w ? undefined : "#f4f4f4", minHeight: w ? undefined : 120, minWidth: w ? undefined : 120 }}
    />
  );
}

export function DoubleReadPreview({ trace }: PreviewProps) {
  const o = trace.output ?? {};
  const [thumb, setThumb] = useState(false);
  return (
    <Stack gap={4}>
      {o.spec && <PlainCanvas spec={o.spec} scale={thumb ? 0.35 : 1.5} delay={30} />}
      <Group gap={4}>
        <Text size="xs" c="dimmed" style={{ cursor: "pointer" }} onClick={() => setThumb((t) => !t)}>
          {thumb ? "full size" : "thumbnail"}
        </Text>
        <Decode d={o.decode} />
      </Group>
      {o.intention && <Text size="xs" c="dimmed" lineClamp={3}>{o.intention}</Text>}
    </Stack>
  );
}

// delay lets the page (and the first composition) paint before a slow render blocks the thread
export function Composition({
  spec,
  scale,
  delay = 0,
  target,
  spatialNotes,
  onSpatialNotesChange,
}: {
  spec: any;
  scale: number;
  delay?: number;
  target: SpatialNote["target"];
  spatialNotes: SpatialNote[];
  onSpatialNotesChange: (notes: SpatialNote[]) => void;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const inputRefs = useRef(new Map<string, HTMLInputElement>());
  const [focusId, setFocusId] = useState<string | null>(null);
  const [errs, setErrs] = useState<string[]>([]);
  const [w, setW] = useState(0);
  const pins = spatialNotes.filter((note) => note.target === target);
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
  useEffect(() => {
    if (focusId) inputRefs.current.get(focusId)?.focus();
  }, [focusId, pins.length]);

  const placePin = (event: React.MouseEvent<HTMLDivElement>) => {
    const canvas = ref.current;
    if (!canvas || !w) return;
    const rect = canvas.getBoundingClientRect();
    const note: SpatialNote = {
      id: crypto.randomUUID(),
      target,
      x: Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)),
      y: Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height)),
      note: "",
    };
    onSpatialNotesChange([...spatialNotes, note]);
    setFocusId(note.id);
  };

  return (
    <>
      <Text size="xs" c="dimmed" mb={4}>Click the image to pin a note.</Text>
      <div
        onClick={placePin}
        style={{ position: "relative", width: "fit-content", maxWidth: "100%", cursor: w ? "crosshair" : "default", lineHeight: 0 }}
      >
        <canvas
          ref={ref}
          style={{
            display: "block",
            width: w * scale || undefined,
            maxWidth: "100%",
            imageRendering: "pixelated",
            border: "1px solid #ddd",
            background: w ? undefined : "#f4f4f4",
            minHeight: w ? undefined : 120,
            minWidth: w ? undefined : 120,
          }}
        />
        {w > 0 && pins.map((pin, index) => (
          <button
            key={pin.id}
            type="button"
            title={`Image note ${index + 1}`}
            aria-label={`Image note ${index + 1}: ${pin.note || "empty note"}`}
            onClick={(event) => {
              event.stopPropagation();
              setFocusId(pin.id);
            }}
            style={{
              position: "absolute",
              left: `${pin.x * 100}%`,
              top: `${pin.y * 100}%`,
              transform: "translate(-50%, -50%)",
              width: 24,
              height: 24,
              borderRadius: "50%",
              border: "2px solid white",
              background: "var(--mantine-color-blue-6)",
              color: "white",
              fontSize: 12,
              fontWeight: 700,
              lineHeight: "20px",
              textAlign: "center",
              cursor: "pointer",
              boxShadow: "0 1px 4px #0008",
            }}
          >
            {index + 1}
          </button>
        ))}
      </div>
      {pins.map((pin, index) => (
        <Group key={pin.id} gap="xs" mt="xs" align="center">
          <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>
            {index + 1} · x {(pin.x * 100).toFixed(1)}%, y {(pin.y * 100).toFixed(1)}%
          </Text>
          <TextInput
            ref={(element) => {
              if (element) inputRefs.current.set(pin.id, element);
              else inputRefs.current.delete(pin.id);
            }}
            aria-label={`Note for image point ${index + 1}`}
            placeholder="What do you notice here?"
            size="xs"
            style={{ flex: 1 }}
            value={pin.note}
            onChange={(event) =>
              onSpatialNotesChange(spatialNotes.map((note) =>
                note.id === pin.id ? { ...note, note: event.currentTarget.value } : note
              ))
            }
          />
          <ActionIcon
            aria-label={`Remove image note ${index + 1}`}
            title="Remove note"
            size="sm"
            variant="subtle"
            color="red"
            onClick={() => {
              onSpatialNotesChange(spatialNotes.filter((note) => note.id !== pin.id));
              if (focusId === pin.id) setFocusId(null);
            }}
          >
            ×
          </ActionIcon>
        </Group>
      ))}
      {errs.length > 0 && <Text size="xs" c="red">{errs.join("; ")}</Text>}
    </>
  );
}

export const Decode = ({ d }: { d: any }) =>
  d ? (
    <Group gap={4}>
      {Object.entries(d.answers ?? d).map(([k, v]) => (
        <Badge key={k} color={v ? "green" : "red"} variant="light">{k}: {String(v)}</Badge>
      ))}
    </Group>
  ) : (
    <Text size="xs" c="dimmed">no decode results in trace</Text>
  );

export function DoubleReadRenderer({ trace, spatialNotes, onSpatialNotesChange }: RendererProps) {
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
          {o.spec && (
            <Composition
              spec={o.spec}
              scale={scale}
              delay={16}
              target="composition"
              spatialNotes={spatialNotes}
              onSpatialNotesChange={onSpatialNotesChange}
            />
          )}
          <Text size="xs" mt={4}>Blind decode:</Text>
          <Decode d={o.decode} />
        </Paper>
        <Paper withBorder p="sm">
          <Text fw={600} size="sm" mb={4}>Pivot removed (ablation)</Text>
          {ablated && (
            <Composition
              spec={ablated}
              scale={scale}
              delay={60}
              target="ablation"
              spatialNotes={spatialNotes}
              onSpatialNotesChange={onSpatialNotesChange}
            />
          )}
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
