// Renderer plug-ins: one component per eval type. Add a new eval by adding an entry here.
import type { FC } from "react";
import type { Trace } from "../api";
import { JsonRenderer } from "./JsonRenderer";
import { VoiceRenderer } from "./VoiceRenderer";
import { DoubleReadRenderer } from "./DoubleReadRenderer";

export interface RendererProps {
  trace: Trace;
  evalName: string;
}
type Renderer = FC<RendererProps> & { keys: [string, string][] };

const RENDERERS: Record<string, Renderer> = {
  voice: VoiceRenderer,
  doubleread: DoubleReadRenderer,
  default: JsonRenderer,
};

export const rendererFor = (evalType: string): Renderer => RENDERERS[evalType] ?? RENDERERS.default;
