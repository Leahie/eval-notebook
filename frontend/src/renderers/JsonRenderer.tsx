import { Code, Text } from "@mantine/core";
import type { RendererProps } from ".";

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
