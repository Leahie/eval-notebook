// Renderer plug-ins: one component per eval type. Add a new eval by adding an entry here.
import type { FC } from "react";
import type { SpatialNote, Trace } from "../api";
import { JsonRenderer, JsonPreview } from "./JsonRenderer";
import { VoiceRenderer, VoicePreview } from "./VoiceRenderer";
import { DoubleReadRenderer, DoubleReadPreview } from "./DoubleReadRenderer";
import { DoubleReadAgentRenderer, DoubleReadAgentPreview } from "./DoubleReadAgentRenderer";

export interface RendererProps {
  trace: Trace;
  evalName: string;
  spatialNotes: SpatialNote[];
  onSpatialNotesChange: (notes: SpatialNote[]) => void;
}
// Compact view of one output, for showing a whole group side by side.
export interface PreviewProps {
  trace: Trace;
  evalName: string;
}
type Renderer = FC<RendererProps> & { keys: [string, string][] };

const RENDERERS: Record<string, Renderer> = {
  voice: VoiceRenderer,
  doubleread: DoubleReadRenderer,
  "doubleread-agent": DoubleReadAgentRenderer,
  default: JsonRenderer,
};
const PREVIEWS: Record<string, FC<PreviewProps>> = {
  voice: VoicePreview,
  doubleread: DoubleReadPreview,
  "doubleread-agent": DoubleReadAgentPreview,
  default: JsonPreview,
};

export const rendererFor = (evalType: string): Renderer => RENDERERS[evalType] ?? RENDERERS.default;
export const previewFor = (evalType: string): FC<PreviewProps> => PREVIEWS[evalType] ?? PREVIEWS.default;
