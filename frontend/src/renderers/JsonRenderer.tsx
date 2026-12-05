import { Code, Text } from "@mantine/core";
import type { PreviewProps, RendererProps } from ".";

export function JsonPreview({ trace }: PreviewProps) {
  return <Code block style={{ maxHeight: 240, overflow: "auto" }}>{JSON.stringify(trace.output, null, 2)}</Code>;
}

export function JsonRenderer({ trace }: RendererProps) {
  return (
    <>
      <Text fw={600} size="sm">Input</Text>
      <Code block mb="sm">{JSON.stringify(trace.input, null, 2)}</Code>
      <Text fw={600} size="sm">Output</Text>
      <Code block>{JSON.stringify(trace.output, null, 2)}</Code>
    </>
  );
}
JsonRenderer.keys = [] as [string, string][];
