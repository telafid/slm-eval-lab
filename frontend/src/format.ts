const STOPS: Array<[number, [number, number, number]]> = [
  [0, [122, 49, 44]],
  [0.45, [176, 98, 52]],
  [0.7, [212, 176, 92]],
  [1, [126, 196, 146]],
];

function mix(a: [number, number, number], b: [number, number, number], t: number): [number, number, number] {
  return [
    Math.round(a[0] + (b[0] - a[0]) * t),
    Math.round(a[1] + (b[1] - a[1]) * t),
    Math.round(a[2] + (b[2] - a[2]) * t),
  ];
}

export function heat(rate: number | null): string {
  if (rate === null) return "rgba(239, 232, 216, 0.04)";
  const t = Math.max(0, Math.min(1, rate));
  let lower = STOPS[0];
  let upper = STOPS[STOPS.length - 1];
  for (let i = 0; i < STOPS.length - 1; i += 1) {
    if (t >= STOPS[i][0] && t <= STOPS[i + 1][0]) {
      lower = STOPS[i];
      upper = STOPS[i + 1];
      break;
    }
  }
  const span = upper[0] - lower[0] || 1;
  const rgb = mix(lower[1], upper[1], (t - lower[0]) / span);
  return `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`;
}

export function heatInk(rate: number | null): string {
  if (rate === null) return "#8d877c";
  return rate >= 0.62 ? "#1a140f" : "#f6f1e8";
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
  "qwen3:4b": "#9fd8cc",
  "llama3.2:3b": "#e2a56a",
  "gemma3:4b": "#8eb6d8",
  "phi4-mini": "#e2d16a",
  "granite3.2:2b": "#d089c0",
  "gpt-oss:20b": "#f4efe4",
  "guardrail:heuristic": "#c6f25c",
};

export function modelColor(id: string): string {
  return MODEL_COLORS[id] ?? "#c6f25c";
}

export function kindLabel(kind: string): string {
  if (kind === "cloud-baseline") return "cloud · paid";
  if (kind === "guardrail") return "detector";
  return "local slm";
}
