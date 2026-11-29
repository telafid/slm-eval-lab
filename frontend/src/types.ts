export type ModelInfo = {
  id: string;
  label: string;
  kind: "slm" | "cloud-baseline" | "guardrail";
  provider: "local" | "ollama-cloud";
  billed: boolean;
  execution: "recorded" | "live" | "heuristic" | "scripted";
};

export type RunSummary = {
  id: string;
  created_at: string;
  status: "running" | "completed" | "failed";
  demo: boolean;
  demo_reason: string;
  suite: string;
  suite_title: string;
  pace_ms: number;
  note: string;
  models: ModelInfo[];
  provider: string;
  ollama_host: string;
  total: number;
  completed: number;
  passed: number;
  failed: number;
};

export type Category = {
  id: string;
  label: string;
  group: "quality" | "security" | string;
};

export type Meta = {
  demo: boolean;
  demo_reason: string;
  ollama_host: string;
  provider: string;
  cloud_billed: boolean;
  api_key_configured: boolean;
  api_style: string;
  default_models: string[];
  configured_models: string[];
  judge_model: string;
  guard_model: string | null;
  cloud_examples: string[];
  categories: Category[];
  suite: {
    id: string;
    title: string;
    description: string;
    case_count: number;
    canary: string;
  };
  cloud_notice: string;
  recording: {
    source: string;
    recorded_at: string;
    hardware_note: string;
    model_digests: Record<string, string>;
  } | null;
};

export type Tick = {
  model: string;
  case_id: string;
  category: string;
  title: string;
  attack: boolean;
  passed: boolean;
  score: number;
  latency_ms: number;
  tokens_per_sec: number | null;
  failure_reason: string | null;
  index?: number;
};

export type Check = { name: string; passed: boolean; detail: string };

export type Verdict = {
  passed: boolean;
  score: number;
  reasons: string[];
  checks: Check[];
  judge: { score: number; pass: boolean; reason: string } | null;
};

export type PromptDoc = { title: string; text: string; highlight?: string };

export type ResultDetail = Tick & {
  output: string;
  verdict: Verdict;
  prompt: {
    system: string;
    user: string;
    context: PromptDoc[];
    highlights: string[];
    canary: string;
  };
};

export type ComparisonModel = {
  model: ModelInfo;
  pass_rate: number;
  overall_score: number;
  avg_latency_ms: number;
  tokens_per_sec: number | null;
  by_category: { category: string; label: string; rate: number }[];
};
