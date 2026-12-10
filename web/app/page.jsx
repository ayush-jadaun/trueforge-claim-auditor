"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Result from "./components/Result";
import RunPanel from "./components/RunPanel";

const ACTIVE = new Set(["queued", "running", "waiting_approval", "waiting_answer"]);

async function api(path, opts) {
  const r = await fetch(`/api${path}`, { cache: "no-store", ...opts });
  const body = await r.json().catch(() => ({ error: `launcher returned ${r.status}` }));
  if (!r.ok) throw Object.assign(new Error(body.error || r.statusText), { body });
  return body;
}

export default function Home() {
  const [cases, setCases] = useState([]);
  const [config, setConfig] = useState(null);
  const [caseId, setCaseId] = useState("");
  const [instruction, setInstruction] = useState("");
  const [edited, setEdited] = useState(false);
  const [run, setRun] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [down, setDown] = useState(false);
  const runRef = useRef(null);

  const loadCases = useCallback(async () => {
    try {
      const [c, cfg] = await Promise.all([api("/cases"), api("/config")]);
      setCases(c);
      setConfig(cfg);
      setDown(false);
      setCaseId((cur) => cur || c.find((x) => x.case_id.startsWith("sample-"))?.case_id || c[0]?.case_id || "");
    } catch {
      setDown(true);
    }
  }, []);

  useEffect(() => { loadCases(); }, [loadCases]);
  useEffect(() => { if (!edited && caseId) setInstruction(`Audit claim ${caseId}`); }, [caseId, edited]);

  const loadResult = useCallback(async (id) => {
    if (!id) return;
    try { setResult(await api(`/result/${encodeURIComponent(id)}`)); } catch { setResult(null); }
  }, []);
  useEffect(() => { setResult(null); loadResult(caseId); }, [caseId, loadResult]);

  // poll the active run; refresh the result while it runs and once when it ends
  useEffect(() => {
    if (!run || !ACTIVE.has(run.state)) return;
    const t = setInterval(async () => {
      try {
        const r = await api(`/runs/${run.run_id}`);
        setRun(r);
        if (r.case_id === caseId) loadResult(r.case_id);
        if (!ACTIVE.has(r.state)) loadCases();
      } catch { /* launcher restarting: keep trying */ }
    }, 1500);
    runRef.current = t;
    return () => clearInterval(t);
  }, [run, caseId, loadResult, loadCases]);

  async function start(e) {
    e?.preventDefault();
    setError("");
    try {
      setRun(await api("/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ case_id: caseId, instruction }) }));
    } catch (err) {
      if (err.body?.run) setRun(err.body.run);
      setError(err.message);
    }
  }

  async function retry() {
    setError("");
    try {
      setRun(await api(`/runs/${run.run_id}/retry`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }));
    } catch (err) { setError(err.message); }
  }

  const busy = run && ACTIVE.has(run.state);

  return (
    <>
      <header className="top">
        <h1>Claim Auditor</h1>
        <span className="sub">Checks a health-insurance settlement line by line. The agent runs on TrueForge; you approve anything it sends.</span>
        <span className="synthetic">Synthetic demo data</span>
      </header>
      <main className="layout">
        <div>
          <form className="panel" onSubmit={start}>
            <h2>New audit</h2>
            {down && (
              <div className="error" role="alert">
                Can't reach the launcher on 127.0.0.1:8765. Start it with <code>python -m claimaudit.server</code>, then{" "}
                <button type="button" className="btn" onClick={loadCases}>try again</button>
              </div>
            )}
            <label className="field">
              <span>Case</span>
              <select value={caseId} onChange={(e) => setCaseId(e.target.value)} disabled={!cases.length}>
                {cases.map((c) => (
                  <option key={c.case_id} value={c.case_id}>
                    {c.case_id} · {c.bill}{c.audited ? " · audited" : ""}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Instruction to the agent</span>
              <input type="text" value={instruction} maxLength={300}
                onChange={(e) => { setInstruction(e.target.value); setEdited(true); }} />
            </label>
            <button className="btn primary block" type="submit" disabled={!caseId || busy || !instruction.trim()}>
              {busy ? "Running…" : "Run"}
            </button>
            {error && <div className="error" role="alert">{error}</div>}
            {config && (
              <div style={{ marginTop: 12 }}>
                <div className="meta" style={{ marginBottom: 4 }}>Models, in fallback order</div>
                <div className="chips">
                  {config.models.length ? config.models.map((m) => (
                    <span key={m.slot} className={`chip${run?.slot === m.slot && busy ? " on" : ""}`} title={m.name}>
                      {m.slot}. {m.label}
                    </span>
                  )) : <span className="chip off">none configured</span>}
                </div>
              </div>
            )}
          </form>
          <RunPanel run={run} config={config} onRetry={retry} />
        </div>
        <Result data={result} />
      </main>
    </>
  );
}
