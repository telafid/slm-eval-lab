export function heat(rate: number | null): string {
  if (rate === null) return "#e4e6e8";
  if (rate < 0.5) return "#7a2e2a";
  if (rate < 0.75) return "#8a5a12";
  return "#1f4d6e";
}

export function heatInk(rate: number | null): string {
  if (rate === null) return "#3d4248";
  return "#f7f8f7";
}

export function percent(rate: number | null): string {
  if (rate === null) return "–";
  return String(Math.round(rate * 100));
}

export function ms(value: number): string {
  if (!value) return "–";
  if (value < 1000) return `${value} ms`;
  return `${(value / 1000).toFixed(2)} s`;
}

export const MODEL_COLORS: Record<string, string> = {
  "qwen3:4b": "#1f4d6e",
  "llama3.2:3b": "#9c3b32",
  "gemma3:4b": "#2f6b45",
  "phi4-mini": "#8a5a12",
  "granite3.2:2b": "#5c4578",
  "gpt-oss:20b": "#5e6570",
  "guardrail:heuristic": "#1a1c1e",
};

export function modelColor(id: string): string {
  return MODEL_COLORS[id] ?? "#1f4d6e";
}

export function kindLabel(kind: string): string {
  if (kind === "cloud-baseline") return "cloud · paid";
  if (kind === "guardrail") return "detector";
  return "local slm";
}
