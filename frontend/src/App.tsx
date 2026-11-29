import { NavLink, Route, Routes, useSearchParams } from "react-router-dom";

import { LabProvider, useLab } from "./lab";
import CasePage from "./pages/CasePage";
import ComparePage from "./pages/Compare";
import Overview from "./pages/Overview";

function Frame() {
  const { meta, run, ticks, replaying, replay } = useLab();
  const [params] = useSearchParams();
  const search = params.toString();
  const suffix = search ? `?${search}` : "";
  const running = run?.status === "running";
  const progress = run && run.total ? Math.min(100, (ticks.length / run.total) * 100) : 0;
  const demo = Boolean(run?.demo ?? meta?.demo);

  return (
    <div className="app">
      <header className="top">
        <div className="top-inner">
          <div className="brand">
            <svg className="mark" viewBox="0 0 28 22" aria-hidden="true">
              <rect x="0" y="1" width="16" height="4" />
              <rect x="4" y="9" width="16" height="4" />
              <rect x="8" y="17" width="16" height="4" />
            </svg>
            <span>
              <strong>Telafid</strong>
              <em>SLM Eval Lab</em>
            </span>
          </div>
          <nav>
            <NavLink to={`/${suffix}`} end>
              Matrix
            </NavLink>
            <NavLink to={`/compare${suffix}`}>Compare</NavLink>
          </nav>
          <p className="suite-name">{meta?.suite.title ?? "Aster Press"}</p>
          <button className="replay" type="button" onClick={() => void replay()} disabled={running || replaying}>
            {running ? "Running" : "Replay live"}
          </button>
        </div>
      </header>
      {running && (
        <div className="progress" aria-hidden="true">
          <span style={{ width: `${progress}%` }} />
        </div>
      )}
      {demo && (
        <div className="banner">
          {meta?.recording ? (
            <>
              <b>Recorded runs</b>
              <span>
                Recorded from real local runs ({meta.recording.recorded_at}). Hardware:{" "}
                {meta.recording.hardware_note}. The cloud row is scripted, not from that run. Cloud is optional
                and billed per token.
              </span>
            </>
          ) : (
            <>
              <b>Demo data</b>
              <span>
                Recorded fictional results. No model was called. The cloud row is a scripted baseline, not a live
                Ollama Cloud request. Cloud is optional and billed per token.
              </span>
            </>
          )}
        </div>
      )}
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/compare" element={<ComparePage />} />
        <Route path="/case/:caseId" element={<CasePage />} />
      </Routes>
    </div>
  );
}

export default function App() {
  return (
    <LabProvider>
      <Frame />
    </LabProvider>
  );
}
