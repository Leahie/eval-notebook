// Binary rubrics (FAQ: binary beats Likert; "pass all" = every criterion yes).
// Each is a yes/no question with a hotkey: press once = yes, again = no, again = clear.
// Add a criterion by adding a line; the backend stores whatever keys it receives.

export interface Criterion {
  key: string;
  hotkey: string;
  label: string;
  question: string;
}

// Per output (one trace).
export const CRITERIA: Criterion[] = [
  { key: "metaphor_clarity", hotkey: "z", label: "Metaphor clear", question: "Do both intended readings land at a glance, without the brief?" },
  { key: "aesthetic", hotkey: "x", label: "Aesthetic", question: "Would you be happy to ship this image as-is?" },
];

// Per group (the N outputs generated for one prompt).
export const GROUP_CRITERIA: Criterion[] = [
  { key: "variety", hotkey: "z", label: "Variety", question: "Do the outputs take clearly different approaches, not the same idea repeated?" },
  { key: "all_on_brief", hotkey: "x", label: "All on brief", question: "Does every output answer the prompt (none drifted to a different brief)?" },
  { key: "any_shippable", hotkey: "c", label: "One is shippable", question: "Is at least one output good enough to use as-is?" },
];

export const cycle = (v: boolean | null | undefined): boolean | null => (v == null ? true : v ? false : null);
