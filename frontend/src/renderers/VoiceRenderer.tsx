import { useRef } from "react";
import { Badge, Group, Paper, SimpleGrid, Stack, Text, Tooltip } from "@mantine/core";
import { useHotkeys } from "@mantine/hooks";
import type { PreviewProps, RendererProps } from ".";
import { mediaUrl } from "../api";

// Compact: the two clips and their target words, for the group view.
export function VoicePreview({ trace, evalName }: PreviewProps) {
  const clips: Clip[] = trace.output?.clips ?? [];
  return (
    <Stack gap={4}>
      {clips.map((c) => (
        <div key={c.label}>
          <Text size="xs">Clip {c.label} · target <b>{c.target}</b> · loudest: {c.top_word}</Text>
          {c.audio && <audio src={mediaUrl(evalName, c.audio)} controls style={{ width: "100%" }} />}
        </div>
      ))}
    </Stack>
  );
}

interface Clip {
  label: string;
  clip: string;
  audio?: string | null;
  text?: string;
  previous_text?: string | null;
  words: [string, number][];
  top_word?: string;
  q?: string;
  target?: string;
}

// Per-word prosody score bars; the context's target word is outlined, the loudest word is dark.
function WordBars({ words, target, top }: { words: [string, number][]; target?: string; top?: string }) {
  const max = Math.max(1, ...words.map(([, s]) => Math.abs(s)));
  return (
    <Group gap={6} align="flex-end" wrap="wrap">
      {words.map(([w, s], i) => {
        const h = 6 + (36 * Math.max(0, s + max)) / (2 * max);
        const isTarget = target && w === target.toLowerCase();
        return (
          <Tooltip key={i} label={`${w}: ${s.toFixed(2)}`}>
            <Stack gap={2} align="center">
              <div style={{ width: 14, height: h, background: w === top ? "#333" : "#adb5bd", borderRadius: 2 }} />
              <Text size="xs" fw={isTarget ? 700 : 400} c={isTarget ? "blue" : undefined}
                style={isTarget ? { borderBottom: "2px solid var(--mantine-color-blue-6)" } : undefined}>
                {w}
              </Text>
            </Stack>
          </Tooltip>
        );
      })}
    </Group>
  );
}

export function VoiceRenderer({ trace, evalName }: RendererProps) {
  const clips: Clip[] = trace.output?.clips ?? [];
  const refs: Clip[] = trace.output?.reference ?? [];
  const players = useRef<Record<string, HTMLAudioElement | null>>({});
  const play = (k: string) => {
    Object.entries(players.current).forEach(([kk, a]) => a && kk !== k && a.pause());
    const a = players.current[k];
    if (a) {
      a.currentTime = 0;
      a.play();
    }
  };
  useHotkeys([
    ["a", () => play("A")],
    ["b", () => play("B")],
    ["f", () => play("ref0")],
    ["space", () => Object.values(players.current).forEach((a) => a?.pause())],
  ]);

  return (
    <Stack>
      <Text size="sm">
        <b>Question:</b> does clip A audibly stress <b>{clips[0]?.target}</b> and clip B stress <b>{clips[1]?.target}</b>?
      </Text>
      <Text size="sm" c="dimmed">
        Spoken: “{trace.input?.spoken}” {trace.input?.raw && <>· source <code>{trace.input.raw}</code></>}
      </Text>
      <SimpleGrid cols={{ base: 1, md: 2 }}>
        {clips.map((c) => (
          <Paper key={c.label} withBorder p="sm">
            <Group justify="space-between">
              <Text fw={700}>Clip {c.label} <Text span size="xs" c="dimmed">(key {c.label})</Text></Text>
              <Badge variant="light">target: {c.target}</Badge>
            </Group>
            <Text size="sm" mt={4}>{c.q}</Text>
            {c.text && c.text !== trace.input?.spoken && <Text size="xs" c="dimmed">sent text: “{c.text}”</Text>}
            {c.previous_text && <Text size="xs" c="dimmed">previous_text: “{c.previous_text}”</Text>}
            {c.audio ? (
              <audio ref={(el) => { players.current[c.label] = el; }} src={mediaUrl(evalName, c.audio)} controls style={{ width: "100%", marginTop: 8 }} />
            ) : (
              <Text c="red" size="sm">audio file missing</Text>
            )}
            <Text size="xs" mt="xs" c="dimmed">
              grader's loudest word: <b>{c.top_word}</b>
            </Text>
            <WordBars words={c.words} target={c.target} top={c.top_word} />
          </Paper>
        ))}
      </SimpleGrid>
      {refs.length > 0 && (
        <Paper withBorder p="sm" bg="gray.0">
          <Text size="sm" fw={600}>Flat takes (no context, for comparison; key F plays take 1)</Text>
          <SimpleGrid cols={{ base: 1, md: 3 }} mt={4}>
            {refs.map((r, i) => (
              <Stack key={r.clip} gap={2}>
                <Text size="xs">{r.label}</Text>
                {r.audio && <audio ref={(el) => { players.current["ref" + i] = el; }} src={mediaUrl(evalName, r.audio)} controls style={{ width: "100%" }} />}
              </Stack>
            ))}
          </SimpleGrid>
        </Paper>
      )}
    </Stack>
  );
}
VoiceRenderer.keys = [
  ["A / B", "play clip A / B from the start"],
  ["F", "play flat take 1"],
  ["Space", "pause all"],
] as [string, string][];
