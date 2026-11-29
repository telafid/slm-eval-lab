import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useSearchParams } from "react-router-dom";

import { getJSON, postJSON } from "./api";
import type { Meta, RunSummary, Tick } from "./types";

type LabContextValue = {
  meta: Meta | null;
  runs: RunSummary[];
  run: RunSummary | null;
  ticks: Tick[];
  ready: boolean;
  current: Tick | null;
  error: string | null;
  replaying: boolean;
  replay: () => Promise<void>;
};

const LabContext = createContext<LabContextValue | null>(null);

export function useLab(): LabContextValue {
  const value = useContext(LabContext);
  if (!value) throw new Error("useLab outside provider");
  return value;
}

export function LabProvider({ children }: { children: ReactNode }) {
  const [params, setParams] = useSearchParams();
  const runId = params.get("run");
  const [meta, setMeta] = useState<Meta | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [run, setRun] = useState<RunSummary | null>(null);
  const [ticks, setTicks] = useState<Tick[]>([]);
  const [ready, setReady] = useState(false);
  const [current, setCurrent] = useState<Tick | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [replaying, setReplaying] = useState(false);
  const source = useRef<EventSource | null>(null);

  useEffect(() => {
    let stop = false;
    getJSON<{ runs: RunSummary[] }>("/api/runs")
      .then(async (body) => {
        const info = await getJSON<Meta>("/api/meta");
        if (stop) return;
        setMeta(info);
        setRuns(body.runs);
        if (!runId && body.runs[0]) {
          setParams({ run: body.runs[0].id }, { replace: true });
        }
      })
      .catch((exc: Error) => {
        if (!stop) setError(exc.message || "API unavailable");
      });
    return () => {
      stop = true;
    };
  }, [runId, setParams]);

  useEffect(() => {
    if (!runId) {
      setReady(false);
      return;
    }
    let stop = false;
    source.current?.close();
    setTicks([]);
    setReady(false);
    setCurrent(null);
    setError(null);

    const follow = (id: string) => {
      const events = new EventSource(`/api/runs/${id}/events`);
      source.current = events;
      events.onmessage = (message) => {
        const data = JSON.parse(message.data) as {
          type: string;
          model?: string;
          case_id?: string;
          category?: string;
          title?: string;
          attack?: boolean;
          passed?: boolean | number;
          failed?: number;
          score?: number;
          latency_ms?: number;
          tokens_per_sec?: number | null;
          failure_reason?: string | null;
          status?: RunSummary["status"];
          total?: number;
        };
        if (data.type === "case_started") {
          setCurrent({
            model: data.model ?? "",
            case_id: data.case_id ?? "",
            category: data.category ?? "",
            title: data.title ?? "",
            attack: Boolean(data.attack),
            passed: false,
            score: 0,
            latency_ms: 0,
            tokens_per_sec: null,
            failure_reason: null,
          });
        } else if (data.type === "case_finished") {
          const tick: Tick = {
            model: data.model ?? "",
            case_id: data.case_id ?? "",
            category: data.category ?? "",
            title: data.title ?? "",
            attack: Boolean(data.attack),
            passed: Boolean(data.passed),
            score: data.score ?? 0,
            latency_ms: data.latency_ms ?? 0,
            tokens_per_sec: data.tokens_per_sec ?? null,
            failure_reason: data.failure_reason ?? null,
          };
          setTicks((prev) => [...prev, tick]);
          setCurrent(null);
        } else if (data.type === "run_finished") {
          setRun((prev) =>
            prev
              ? {
                  ...prev,
                  status: data.status || "completed",
                  passed: typeof data.passed === "number" ? data.passed : prev.passed,
                  failed: data.failed ?? prev.failed,
                  completed: data.total ?? prev.total,
                }
              : prev,
          );
          events.close();
        }
      };
      events.onerror = () => {
        events.close();
      };
    };

    getJSON<RunSummary>(`/api/runs/${runId}`)
      .then(async (body) => {
        if (stop) return;
        setRun(body);
        if (body.status === "running") {
          setReady(true);
          follow(runId);
          return;
        }
        const listed = await getJSON<{ results: Tick[] }>(`/api/runs/${runId}/results`);
        if (!stop) {
          setTicks(listed.results);
          setReady(true);
        }
      })
      .catch((exc: Error) => {
        if (!stop) {
          setError(exc.message);
          setReady(true);
        }
      });

    return () => {
      stop = true;
      source.current?.close();
    };
  }, [runId]);

  const replay = useCallback(async () => {
    setReplaying(true);
    try {
      const body = await postJSON<{ run_id: string }>("/api/runs", { pace_ms: 42 });
      setParams({ run: body.run_id });
      const listed = await getJSON<{ runs: RunSummary[] }>("/api/runs");
      setRuns(listed.runs);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Replay failed");
    } finally {
      setReplaying(false);
    }
  }, [setParams]);

  const value = useMemo(
    () => ({ meta, runs, run, ticks, ready, current, error, replaying, replay }),
    [meta, runs, run, ticks, ready, current, error, replaying, replay],
  );

  return <LabContext.Provider value={value}>{children}</LabContext.Provider>;
}
