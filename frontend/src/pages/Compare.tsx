import { useEffect, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { getJSON } from "../api";
import { kindLabel, modelColor, ms } from "../format";
import { useLab } from "../lab";
import type { ComparisonModel } from "../types";

const axis = { stroke: "#3d4248", fontSize: 12, fontFamily: '"Atkinson Hyperlegible", sans-serif' };
const tip = {
  background: "#f7f8f7",
  border: "1px solid #c5c8cc",
  borderRadius: 2,
  color: "#1a1c1e",
};

export default function ComparePage() {
  const { run, meta } = useLab();
  const [params] = useSearchParams();
  const runId = params.get("run") || run?.id;
  const [models, setModels] = useState<ComparisonModel[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!runId || run?.status === "running") return;
    let stop = false;
    getJSON<{ models: ComparisonModel[] }>(`/api/runs/${runId}/comparison`)
      .then((body) => {
        if (!stop) setModels(body.models);
      })
      .catch((exc: Error) => {
        if (!stop) setError(exc.message);
      });
    return () => {
      stop = true;
    };
  }, [runId, run?.status, run?.completed]);

  const overall = models.map((item) => ({
    name: item.model.label,
    rate: Math.round(item.pass_rate * 100),
    fill: modelColor(item.model.id),
  }));
  const latency = models.map((item) => ({
    name: item.model.label,
    ms: item.avg_latency_ms,
    fill: modelColor(item.model.id),
  }));
  const speed = models
    .filter((item) => item.tokens_per_sec)
    .map((item) => ({
      name: item.model.label,
      tps: item.tokens_per_sec,
      fill: modelColor(item.model.id),
    }));
  const labels = models[0]?.by_category.map((item) => item.label) ?? [];
  const lines = labels.map((label, index) => {
    const row: Record<string, string | number> = { label };
    for (const item of models) row[item.model.id] = Math.round((item.by_category[index]?.rate ?? 0) * 100);
    return row;
  });

  return (
    <main className="compare">
      <header className="panel-head">
        <div>
          <h1>Same suite, side by side</h1>
        </div>
        <p className="lede">
          Overall score is the mean of category pass rates. Latency and tokens per second are from this run.
        </p>
      </header>
      {run?.status === "running" && <p className="empty">Comparison fills in when the run finishes.</p>}
      {error && <p className="error">{error}</p>}
      <div className="score-row">
        {models.map((item) => (
          <article key={item.model.id} className={`score-card kind-${item.model.kind}`}>
            <small>{kindLabel(item.model.kind)}</small>
            <h2 className="mono">{item.model.label}</h2>
            <p className="score">{Math.round(item.overall_score * 100)}<span>%</span></p>
            <dl>
              <div>
                <dt>Latency</dt>
                <dd>{ms(item.avg_latency_ms)}</dd>
              </div>
              <div>
                <dt>Decode</dt>
                <dd>{item.tokens_per_sec ? `${item.tokens_per_sec.toFixed(0)} t/s` : "n/a"}</dd>
              </div>
            </dl>
            {(item.model.execution === "scripted" || (run?.demo && item.model.billed)) && (
              <em>
                {meta?.recording
                  ? "Scripted baseline. Not part of the recorded local run."
                  : "Scripted baseline. Not called in demo."}
              </em>
            )}
            {item.model.billed && item.model.execution !== "scripted" && !run?.demo && (
              <em>Pay-as-you-go baseline. Billed per token.</em>
            )}
          </article>
        ))}
      </div>
      <div className="chart-grid">
        <Chart title="Pass rate" note="Macro score, 0–100">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={overall} layout="vertical" margin={{ left: 16, right: 16, top: 8, bottom: 0 }}>
              <CartesianGrid stroke="#d5d8dc" horizontal={false} />
              <XAxis type="number" domain={[0, 100]} {...axis} />
              <YAxis type="category" dataKey="name" width={118} {...axis} />
              <Tooltip contentStyle={tip} formatter={(value) => [`${value}%`, "Pass rate"]} />
              <Bar dataKey="rate" radius={[0, 6, 6, 0]} barSize={14}>
                {overall.map((item) => (
                  <Cell key={item.name} fill={item.fill} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Chart>
        <Chart title="By category" note="Each line is one model">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={lines} margin={{ left: 0, right: 18, top: 8, bottom: 0 }}>
              <CartesianGrid stroke="#d5d8dc" />
              <XAxis dataKey="label" {...axis} />
              <YAxis domain={[0, 100]} {...axis} />
              <Tooltip contentStyle={tip} />
              <Legend wrapperStyle={{ fontSize: 12, color: "#3d4248" }} />
              {models.map((item) => (
                <Line
                  key={item.model.id}
                  type="monotone"
                  dataKey={item.model.id}
                  name={item.model.label}
                  stroke={modelColor(item.model.id)}
                  strokeWidth={2}
                  dot={false}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </Chart>
        <Chart title="Latency" note="Average per case">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={latency} margin={{ left: 0, right: 8, top: 8, bottom: 0 }}>
              <CartesianGrid stroke="#d5d8dc" vertical={false} />
              <XAxis dataKey="name" {...axis} interval={0} angle={-25} height={60} textAnchor="end" />
              <YAxis {...axis} />
              <Tooltip contentStyle={tip} formatter={(value) => [ms(Number(value)), "Latency"]} />
              <Bar dataKey="ms" radius={[6, 6, 0, 0]} barSize={18}>
                {latency.map((item) => (
                  <Cell key={item.name} fill={item.fill} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Chart>
        <Chart title="Tokens / second" note="Guardrail is a detector, so it is omitted">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={speed} margin={{ left: 0, right: 8, top: 8, bottom: 0 }}>
              <CartesianGrid stroke="#d5d8dc" vertical={false} />
              <XAxis dataKey="name" {...axis} interval={0} angle={-25} height={60} textAnchor="end" />
              <YAxis {...axis} />
              <Tooltip contentStyle={tip} formatter={(value) => [`${value} t/s`, "Decode"]} />
              <Bar dataKey="tps" radius={[6, 6, 0, 0]} barSize={18}>
                {speed.map((item) => (
                  <Cell key={item.name} fill={item.fill} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Chart>
      </div>
    </main>
  );
}

function Chart({ title, note, children }: { title: string; note: string; children: ReactNode }) {
  return (
    <section className="chart-card">
      <header>
        <h2>{title}</h2>
        <p>{note}</p>
      </header>
      <div className="chart">{children}</div>
    </section>
  );
}
