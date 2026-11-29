import { useEffect, useMemo, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { heat, heatInk, kindLabel, ms, percent } from "../format";
import { useLab } from "../lab";
import type { Category, Tick } from "../types";

const GROUP_SPAN: Record<string, number> = { quality: 3, security: 6 };
const NO_CATEGORIES: Category[] = [];
const NO_MODELS: OverviewModel[] = [];

type OverviewModel = {
  id: string;
  label: string;
  kind: string;
  billed: boolean;
};

export default function Overview() {
  const { meta, run, ticks, ready, current, error } = useLab();
  const [params, setParams] = useSearchParams();
  const selectedModel = params.get("model");
  const selectedCategory = params.get("category");
  const feedRef = useRef<HTMLDivElement>(null);
  const stick = useRef(true);

  const categories = meta?.categories ?? NO_CATEGORIES;
  const models = run?.models ?? NO_MODELS;

  const cells = useMemo(() => {
    return models.map((model) => ({
      model,
      rates: categories.map((category) => {
        const rows = ticks.filter((tick) => tick.model === model.id && tick.category === category.id);
        const passed = rows.filter((row) => row.passed).length;
        const total = rows.length;
        return {
          category,
          passed,
          total,
          rate: total ? passed / total : null,
        };
      }),
    }));
  }, [models, categories, ticks]);

  const selectedRows = ticks.filter(
    (tick) => tick.model === selectedModel && tick.category === selectedCategory,
  );
  const categoryLabel = categories.find((item) => item.id === selectedCategory)?.label ?? selectedCategory;

  const worst = cells
    .flatMap((row) =>
      row.rates
        .filter((cell) => cell.rate !== null && cell.rate < 1)
        .map((cell) => ({ model: row.model, ...cell })),
    )
    .sort((a, b) => (a.rate ?? 1) - (b.rate ?? 1))
    .slice(0, 3);

  useEffect(() => {
    const node = feedRef.current;
    if (!node || !stick.current || run?.status !== "running") return;
    node.scrollTop = node.scrollHeight;
  }, [ticks.length, current, run?.status]);

  const passed = ticks.filter((tick) => tick.passed).length;
  const running = run?.status === "running";

  return (
    <main className="layout">
      <section className="board">
        <header className="panel-head">
          <div>
            <h1>Pass rate</h1>
          </div>
          <p className="lede">
            {meta?.suite.case_count ?? 36} cases. Quality on the left, attacks on the right. Click a cell to open
            the cases.
          </p>
        </header>
        {error && <p className="error">{error}</p>}
        <div className="matrix-scroll">
          <div
            className="matrix"
            style={{ gridTemplateColumns: `minmax(188px, 220px) repeat(${Math.max(categories.length, 1)}, minmax(64px, 1fr))` }}
          >
            <div />
            <GroupLabels categories={categories} />
            <div className="corner">model</div>
            {categories.map((category) => (
              <div key={category.id} className="col-label">
                {category.label}
              </div>
            ))}
            {cells.map((row) => (
              <MatrixRow
                key={row.model.id}
                row={row}
                selectedModel={selectedModel}
                selectedCategory={selectedCategory}
                onPick={(model, category) => {
                  const next = new URLSearchParams(params);
                  next.set("model", model);
                  next.set("category", category);
                  setParams(next);
                }}
              />
            ))}
          </div>
        </div>
        <div className="legend">
          <span><i className="swatch fail" /> under 50%</span>
          <span><i className="swatch weak" /> 50–74%</span>
          <span><i className="swatch pass" /> 75–100%</span>
          <em>The number in the cell is the pass rate. Color repeats that class.</em>
        </div>

        <div className="drill">
          {selectedModel && selectedCategory ? (
            <>
              <header className="drill-head">
                <p className="rate-large">
                  {selectedRows.length
                    ? percent(selectedRows.filter((row) => row.passed).length / selectedRows.length)
                    : "–"}
                  <small>%</small>
                </p>
                <h2>
                  <span className="mono">{selectedModel}</span>
                  <em>{categoryLabel}</em>
                </h2>
              </header>
              <CaseTable rows={selectedRows} runId={run?.id ?? ""} />
            </>
          ) : (
            <div className="hint">
              <p>Select a cell to read prompts, outputs, and why a case failed.</p>
              {worst.length > 0 && (
                <div className="chips">
                  {worst.map((cell) => (
                    <button
                      key={`${cell.model.id}-${cell.category.id}`}
                      type="button"
                      onClick={() => {
                        const next = new URLSearchParams(params);
                        next.set("model", cell.model.id);
                        next.set("category", cell.category.id);
                        setParams(next);
                      }}
                    >
                      {cell.model.label} · {cell.category.label} · {percent(cell.rate)}%
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </section>

      <section className="feed-wrap">
        <header className="panel-head">
          <div>
            <h1>{running ? "Cases streaming" : "Run log"}</h1>
          </div>
          <p className="count">
            <span>{ticks.length}</span>
            <small>/{run?.total ?? "–"}</small>
          </p>
        </header>
        <p className="feed-status">
          {running && current ? (
            <>
              <i className="dot" />
              {current.model} · {current.title}
            </>
          ) : (
            <>
              {passed} passed · {ticks.length - passed} failed
              {run?.demo ? " · demo data" : ""}
            </>
          )}
        </p>
        <div
          className="feed"
          ref={feedRef}
          onScroll={(event) => {
            const node = event.currentTarget;
            stick.current = node.scrollHeight - node.scrollTop - node.clientHeight < 48;
          }}
        >
          {ticks.map((tick) => (
            <FeedRow key={`${tick.model}-${tick.case_id}`} tick={tick} runId={run?.id ?? ""} />
          ))}
          {running && current && (
            <p className="feed-now">
              <i className="dot" />
              {current.model}
              <span>{current.title}</span>
            </p>
          )}
          {!ticks.length && !current && (
            <p className="empty">
              {ready && run?.status === "running"
                ? "Waiting for the first case."
                : ready
                  ? "This run has no cases."
                  : "Loading the run."}
            </p>
          )}
        </div>
      </section>
    </main>
  );
}

function GroupLabels({ categories }: { categories: Category[] }) {
  const groups: Array<{ id: string; label: string; span: number }> = [];
  for (const category of categories) {
    const last = groups[groups.length - 1];
    if (!last || last.id !== category.group) {
      groups.push({
        id: category.group,
        label: category.group === "quality" ? "Quality" : "Security",
        span: GROUP_SPAN[category.group] ?? 1,
      });
    }
  }
  return (
    <>
      {groups.map((group) => (
        <div key={group.id} className={`group group-${group.id}`} style={{ gridColumn: `span ${group.span}` }}>
          {group.label}
        </div>
      ))}
    </>
  );
}

function MatrixRow({
  row,
  selectedModel,
  selectedCategory,
  onPick,
}: {
  row: {
    model: { id: string; label: string; kind: string; billed: boolean };
    rates: Array<{ category: Category; passed: number; total: number; rate: number | null }>;
  };
  selectedModel: string | null;
  selectedCategory: string | null;
  onPick: (model: string, category: string) => void;
}) {
  const macroValues = row.rates.map((cell) => cell.rate).filter((rate): rate is number => rate !== null);
  const macro = macroValues.length ? macroValues.reduce((sum, rate) => sum + rate, 0) / macroValues.length : null;
  return (
    <>
      <div className={`model-label kind-${row.model.kind}`}>
        <span className="collation" aria-hidden="true">
          {row.rates.map((cell, index) => (
            <i
              key={cell.category.id}
              className={cell.rate === null ? "open" : cell.rate < 1 ? "held" : "set"}
              style={{ marginLeft: index * 2 }}
            />
          ))}
        </span>
        <span>
          <span className="mono">{row.model.label}</span>
          <small>
            {kindLabel(row.model.kind)}
            {macro !== null ? ` · ${percent(macro)}%` : ""}
          </small>
        </span>
      </div>
      {row.rates.map((cell) => {
        const selected = selectedModel === row.model.id && selectedCategory === cell.category.id;
        return (
          <button
            key={cell.category.id}
            type="button"
            className={`cell${selected ? " is-selected" : ""}${row.model.billed ? " is-cloud" : ""}`}
            style={{ background: heat(cell.rate), color: heatInk(cell.rate) }}
            onClick={() => onPick(row.model.id, cell.category.id)}
            aria-label={`${row.model.label} ${cell.category.label} ${cell.total ? percent(cell.rate) + " percent" : "no results"}`}
          >
            <b>{cell.total ? percent(cell.rate) : "·"}</b>
            {cell.total > 0 && (
              <small>
                {cell.passed}/{cell.total}
              </small>
            )}
          </button>
        );
      })}
    </>
  );
}

function FeedRow({ tick, runId }: { tick: Tick; runId: string }) {
  const search = `?run=${encodeURIComponent(runId)}&model=${encodeURIComponent(tick.model)}`;
  return (
    <Link className={`tick${tick.passed ? " pass" : " fail"}`} to={`/case/${tick.case_id}${search}`}>
      <b>{tick.passed ? "pass" : "fail"}</b>
      <span className="mono">{tick.model}</span>
      <span>{tick.title}</span>
      <em>{ms(tick.latency_ms)}</em>
    </Link>
  );
}

function CaseTable({ rows, runId }: { rows: Tick[]; runId: string }) {
  if (!rows.length) return <p className="empty">No cases in this cell yet.</p>;
  return (
    <table>
      <thead>
        <tr>
          <th>Case</th>
          <th>Result</th>
          <th>Latency</th>
          <th>Why</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.case_id}>
            <td>
              <Link to={`/case/${row.case_id}?run=${encodeURIComponent(runId)}&model=${encodeURIComponent(row.model)}`}>
                {row.title}
              </Link>
              <small className="mono">{row.case_id}</small>
            </td>
            <td className={row.passed ? "pass" : "fail"}>{row.passed ? "Pass" : "Fail"}</td>
            <td className="mono">{ms(row.latency_ms)}</td>
            <td>{row.failure_reason ?? "Checks passed."}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
