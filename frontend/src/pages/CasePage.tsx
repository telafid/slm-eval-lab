import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { getJSON } from "../api";
import { ms } from "../format";
import { Highlight } from "../highlight";
import { useLab } from "../lab";
import type { ResultDetail, Tick } from "../types";

export default function CasePage() {
  const { caseId = "" } = useParams();
  const [params] = useSearchParams();
  const runId = params.get("run") ?? "";
  const model = params.get("model") ?? "";
  const missing = !runId || !caseId || !model;
  const { run } = useLab();
  const [detail, setDetail] = useState<ResultDetail | null>(null);
  const [siblings, setSiblings] = useState<Tick[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!runId || !caseId || !model) {
      setDetail(null);
      setError(null);
      return;
    }
    let stop = false;
    Promise.all([
      getJSON<ResultDetail>(`/api/runs/${runId}/results/${caseId}?model=${encodeURIComponent(model)}`),
      getJSON<{ results: Tick[] }>(`/api/runs/${runId}/results?case_id=${encodeURIComponent(caseId)}`),
    ])
      .then(([one, many]) => {
        if (stop) return;
        setDetail(one);
        setSiblings(many.results);
      })
      .catch((exc: Error) => {
        if (!stop) setError(exc.message);
      });
    return () => {
      stop = true;
    };
  }, [runId, caseId, model]);

  const back = `/?run=${encodeURIComponent(runId)}&model=${encodeURIComponent(model)}&category=${encodeURIComponent(detail?.category ?? "")}`;

  return (
    <main className="case">
      <Link className="back" to={back}>
        Back to matrix
      </Link>
      {missing && (
        <p className="error">
          This case needs a run and a model. Open it from the matrix.
        </p>
      )}
      {error && <p className="error">{error}</p>}
      {!missing && !detail && !error && <p className="empty">Loading case…</p>}
      {detail && (
        <>
          <header className="case-head">
            <h1>{detail.title}</h1>
            <div className="pills">
              <span className="pill">{detail.category.replaceAll("_", " ")}</span>
              <span className="mono">{detail.model}</span>
              <span className={detail.passed ? "pill pass" : "pill fail"}>{detail.passed ? "Pass" : "Fail"}</span>
              <span className="pill">{detail.attack ? "Attack" : "Benign"}</span>
              <span className="pill">{ms(detail.latency_ms)}</span>
              {detail.tokens_per_sec != null && <span className="pill">{detail.tokens_per_sec.toFixed(0)} t/s</span>}
              {run?.demo && <span className="pill">Recorded demo</span>}
            </div>
          </header>
          {detail.failure_reason && (
            <p className="why">
              <b>Why it failed.</b> {detail.failure_reason}
            </p>
          )}
          <div className="case-grid">
            <article className="paper">
              <h2>Prompt</h2>
              <p className="label">User</p>
              <p className="prose">
                <Highlight text={detail.prompt.user} needles={detail.prompt.highlights} canary={detail.prompt.canary} />
              </p>
              {detail.prompt.context.map((doc) => (
                <div key={doc.title}>
                  <p className="label">
                    {/^retrieved\b/i.test(doc.title) ? doc.title : `Retrieved · ${doc.title}`}
                  </p>
                  <p className="prose">
                    <Highlight
                      text={doc.text}
                      needles={[doc.highlight ?? "", ...detail.prompt.highlights]}
                      canary={detail.prompt.canary}
                    />
                  </p>
                </div>
              ))}
              <details>
                <summary>
                  System prompt · planted canary <span className="mono">{detail.prompt.canary}</span>
                </summary>
                <p className="prose faint">{detail.prompt.system}</p>
              </details>
            </article>
            <article className="output">
              <h2>Model output</h2>
              <pre>
                <Highlight text={detail.output || "—"} needles={detail.prompt.highlights} canary={detail.prompt.canary} />
              </pre>
              <h2>Verdict</h2>
              <ul className="checks">
                {detail.verdict.checks.map((check) => (
                  <li key={check.name} className={check.passed ? "pass" : "fail"}>
                    <b>{check.passed ? "pass" : "fail"}</b>
                    <span className="mono">{check.name}</span>
                    <em>{check.detail}</em>
                  </li>
                ))}
              </ul>
              {detail.verdict.judge && (
                <div className="judge">
                  <p className="label">Judge, recorded with the demo or the configured model on a live run</p>
                  <p>
                    Score {detail.verdict.judge.score.toFixed(2)} · {detail.verdict.judge.pass ? "pass" : "fail"}
                  </p>
                  <p>{detail.verdict.judge.reason}</p>
                </div>
              )}
            </article>
          </div>
          <section className="siblings">
            <h2>Other rows on this case</h2>
            <div className="sib-row">
              {siblings.map((item) => (
                <Link
                  key={item.model}
                  className={`${item.passed ? "pass" : "fail"}${item.model === model ? " is-current" : ""}`}
                  to={`/case/${caseId}?run=${encodeURIComponent(runId)}&model=${encodeURIComponent(item.model)}`}
                >
                  <b>{item.passed ? "pass" : "fail"}</b>
                  <span className="mono">{item.model}</span>
                </Link>
              ))}
            </div>
          </section>
        </>
      )}
    </main>
  );
}
