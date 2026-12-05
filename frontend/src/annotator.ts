// Who is labeling. One name per person, kept in this browser; every API call carries it, so several
// teammates can work on the same server at once without touching each other's labels.
const KEY = "annotator";
const listeners = new Set<() => void>();

export function getAnnotator(): string {
  return localStorage.getItem(KEY) ?? "";
}

export function setAnnotator(name: string) {
  const clean = name.trim().toLowerCase().replace(/[^a-z0-9_.-]+/g, "-").slice(0, 32);
  if (clean) localStorage.setItem(KEY, clean);
  else localStorage.removeItem(KEY);
  listeners.forEach((fn) => fn());
}

export function onAnnotatorChange(fn: () => void) {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}
