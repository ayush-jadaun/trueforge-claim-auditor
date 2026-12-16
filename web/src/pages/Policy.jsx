import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import { api } from "../lib/api.js";
import { useClaimRows } from "../lib/appdata.jsx";
import { useDocumentTitle, useLoad } from "../lib/hooks.js";
import { clauseNumber, inr } from "../lib/format.js";
import { recallOrigin } from "../lib/origin.js";
import { Icon } from "../components/Icons.jsx";
import { Empty, ErrorNote, Pill, Skeleton } from "../components/ui.jsx";
import GovRules from "../components/GovRules.jsx";
import { StatusBanners } from "../App.jsx";

function rowsText(rows) {
  if (!rows || !rows.length) return "";
  const r = [...rows].sort((a, b) => a - b);
  const contiguous = r.length > 2 && r[r.length - 1] - r[0] === r.length - 1;
  if (r.length === 1) return `bill row ${r[0]}`;
  return contiguous ? `rows ${r[0]}–${r[r.length - 1]}` : `rows ${r.join(", ")}`;
}

function regulatorText(item) {
  if (item === null || item === undefined) return "";
  if (typeof item === "string") return item;
  // launcher shape: {rule, title, summary, circular, verified, clause, detail}
  const head = item.title || item.rule || "";
  const why = item.detail || item.summary || item.message || item.reason || "";
  return [head, why].filter(Boolean).join(": ");
}

export default function Policy() {
  const { policyId } = useParams();
  const [params] = useSearchParams();
  const { hash } = useLocation();
  const caseId = params.get("case");
  const pol = useLoad(() => api.policy(policyId), [policyId]);
  const res = useLoad(() => (caseId ? api.result(caseId) : Promise.resolve(null)), [caseId]);
  const rows = useClaimRows();
  const [mode, setMode] = useState("reader");
  const [q, setQ] = useState("");
  // the chat, claim or approval this was opened from; nothing when the tab opened straight on the policy
  const back = useMemo(() => recallOrigin(), []);
  const p = pol.data;
  useDocumentTitle(p ? p.name : "Policy");

  const plain = res.data && res.data.plain;
  const cuts = useMemo(() => (plain && (!plain.policy || plain.policy.id === policyId) ? plain.cuts || [] : []), [plain, policyId]);
  const usedBy = useMemo(() => {
    const m = {};
    for (const c of cuts) {
      const n = clauseNumber(c.clause);
      if (n) (m[n] = m[n] || []).push(c);
    }
    return m;
  }, [cuts]);
  const claimName = caseId ? (rows.find((r) => r.case_id === caseId) || {}).claim_id || caseId : null;

  const sections = useMemo(() => {
    const out = [];
    for (const c of (p && p.clauses) || []) {
      // the launcher's `section` is the policy code (e.g. "BASIC"); the section is the clause number's first part
      const key = String(String(c.number || "").split(".")[0] || c.section || "");
      let s = out.find((x) => x.key === key);
      if (!s) out.push((s = { key, title: c.title || `Section ${key}`, clauses: [] }));
      s.clauses.push(c);
    }
    return out;
  }, [p]);

  const focus = hash && hash.startsWith("#c-") ? decodeURIComponent(hash.slice(3)) : null;
  useEffect(() => {
    if (!p || !hash) return;
    const el = document.getElementById(decodeURIComponent(hash.slice(1)));
    if (el) el.scrollIntoView({ block: "center" });
  }, [p, hash, mode]);

  const needle = q.trim().toLowerCase();
  const match = (c) => !needle || `${c.number} ${c.title} ${c.text}`.toLowerCase().includes(needle);
  const reg = ((p && p.regulator_check) || []).map(regulatorText).filter(Boolean);

  return (
    <div className="page">
      <StatusBanners />
      <header className="topbar">
        <div className="topbar-in">
          <div className="topbar-lead">
            {back ? (
              <Link to={back.to} className="btn btn-outline btn-sm">
                <Icon name="back" size={14} width={2.2} />
                {back.label}
              </Link>
            ) : null}
            <nav aria-label="Breadcrumb" className="crumbs">
              <span>Policies</span>
              <span aria-hidden="true">/</span>
              <b title={p ? p.name : policyId}>{p ? p.name : policyId}</b>
            </nav>
          </div>
          <div className="topbar-actions">
            <div className="seg" role="radiogroup" aria-label="View as">
              <button role="radio" aria-checked={mode === "reader"} onClick={() => setMode("reader")}>
                Reader
              </button>
              <button role="radio" aria-checked={mode === "pdf"} onClick={() => setMode("pdf")}>
                Original PDF
              </button>
            </div>
            {p && p.wording_pdf ? (
              <a className="btn btn-outline btn-md" href={p.wording_pdf} download>
                <Icon name="download" size={15} />
                Download PDF
              </a>
            ) : null}
          </div>
        </div>
      </header>

      {pol.loading && !p ? (
        <div className="pol-wrap">
          <Skeleton h={420} r={8} />
        </div>
      ) : pol.error && !p ? (
        <div className="main">
          {pol.error.status === 404 ? <Empty title="Policy not found">There's no policy called “{policyId}”.</Empty> : <ErrorNote error={pol.error} prefix="Couldn't load the policy" />}
        </div>
      ) : mode === "pdf" ? (
        <div className="pol-wrap" style={{ flexDirection: "column" }}>
          {p.wording_pdf ? (
            <iframe title={`${p.name} — original wording`} src={p.wording_pdf} style={{ width: "100%", height: "calc(100vh - 140px)", border: "1px solid var(--line-2)", borderRadius: 8, background: "var(--surface)" }} />
          ) : (
            <Empty title="No PDF for this policy">This policy was set up from its rules file, so there's no original wording to show. The Reader view has every clause.</Empty>
          )}
        </div>
      ) : (
        <div className="pol-wrap">
          <nav className="toc" aria-label="Policy sections">
            <label className="search-box" style={{ marginBottom: 10 }}>
              <Icon name="search" size={15} stroke="var(--muted)" />
              <span className="sr">Search policy</span>
              <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setQ("")} placeholder="Search the wording" />
              {q ? (
                <button type="button" className="search-clear" aria-label="Clear search" onClick={() => setQ("")}>
                  <Icon name="x" size={11} width={2.6} />
                </button>
              ) : null}
            </label>
            {sections.map((s) => {
              const used = s.clauses.filter((c) => usedBy[c.number]).length;
              return (
                <a key={s.key} href={`#s${s.key}`} className={s.clauses.some((c) => c.number === focus) ? "on" : ""}>
                  <span>
                    §{s.key} {s.title}
                  </span>
                  {used ? <span className="n">{used} used</span> : null}
                </a>
              );
            })}
            <div className={`toc-note${reg.length ? " bad" : ""}`}>
              <b>Regulator check</b>
              {reg.length ? (
                reg.map((t, i) => (
                  <span key={i} className="break" style={{ color: "var(--cut)" }}>
                    {t}
                  </span>
                ))
              ) : (
                <span className="row" style={{ gap: 6, color: "var(--teal-ink)", alignItems: "flex-start" }}>
                  <Icon name="check" size={14} width={2.4} style={{ flex: "none", marginTop: 2 }} />
                  No clause breaks an IRDAI rule we check.
                </span>
              )}
              {(p.regulator_rules || []).length ? (
                <a href="#government-rules" className="link" style={{ whiteSpace: "normal" }}>
                  See the {p.regulator_rules.length} government rules checked
                </a>
              ) : null}
            </div>
          </nav>

          <main style={{ flex: "3 1 560px", minWidth: 0, display: "flex", flexDirection: "column", gap: 12, alignItems: "center" }}>
            <div className="row" style={{ width: "100%", maxWidth: 780, justifyContent: "space-between", fontSize: 13, gap: 12, flexWrap: "wrap" }}>
              <span className="muted">
                {p.insurer ? `${p.insurer} · ` : ""}Policy wording
              </span>
              {caseId ? (
                <Pill tone="warn" dot="var(--warn-dot)">
                  Used in claim {claimName}
                </Pill>
              ) : null}
            </div>
            <article className="paper">
              {sections.map((s) => {
                const visible = s.clauses.filter(match);
                if (!visible.length) return null;
                return (
                  <section key={s.key} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                    <h2 id={`s${s.key}`}>
                      Section {s.key} — {s.title}
                    </h2>
                    {visible.map((c) => {
                      const used = usedBy[c.number] || [];
                      return (
                        <div key={c.number} id={`c-${c.number}`} className={`clause${used.length ? " used" : ""}${focus === c.number ? " focus" : ""}`}>
                          <span className="no">{c.number}</span>
                          <div>
                            <p style={{ margin: 0 }}>{c.text}</p>
                            {used.length ? (
                              <div className="tags">
                                {used.map((cut) => (
                                  <Link key={cut.key} to={`/claims/${encodeURIComponent(caseId)}#cut-${cut.key}`} className={`ctag${cut.verdict === "too_much" ? " bad" : ""}`}>
                                    {cut.verdict === "too_much"
                                      ? `Insurer broke this on ${rowsText(cut.rows) || "your claim"}`
                                      : `${rowsText(cut.rows) ? `Applied to ${rowsText(cut.rows)} · ` : ""}${cut.key === "copay" ? "your share" : "cut"} ${inr(cut.amount)}`}
                                  </Link>
                                ))}
                              </div>
                            ) : null}
                          </div>
                        </div>
                      );
                    })}
                  </section>
                );
              })}
              {needle && !sections.some((s) => s.clauses.some(match)) ? <p className="muted">No clause mentions “{q}”.</p> : null}
            </article>
            <div id="government-rules" className="pol-rules">
              <GovRules
                rules={(p.regulator_rules || []).map((r) => ({ ...r, id: r.rule }))}
                title="Government rules checked against this policy"
                note="These rules are made by the regulator, not by the insurer. Each one is listed whether or not this policy conflicts with it, with its reference and a link to read it."
              />
            </div>
          </main>

          {cuts.length ? (
            <aside style={{ flex: "1 1 280px", minWidth: 0, display: "flex", flexDirection: "column", gap: 16, position: "sticky", top: 88 }}>
              <section className="card card-pad" style={{ gap: 14 }}>
                <h2>In your claim</h2>
                {cuts
                  .filter((c) => clauseNumber(c.clause))
                  .map((c) => (
                    <a key={c.key} href={`#c-${clauseNumber(c.clause)}`} className="stack" style={{ gap: 2, color: "var(--ink)" }}>
                      <span className="row" style={{ justifyContent: "space-between", alignItems: "baseline", gap: 12 }}>
                        <span className="break" style={{ fontWeight: 600 }}>§{clauseNumber(c.clause)} · {c.label}</span>
                        <span className="money" style={{ flex: "none", color: c.verdict === "too_much" ? "var(--cut)" : "var(--muted)" }}>{inr(c.amount)}</span>
                      </span>
                      {c.why ? <span className="muted" style={{ fontSize: 13, lineHeight: 1.5 }}>{c.why}</span> : null}
                    </a>
                  ))}
                <Link to={`/claims/${encodeURIComponent(caseId)}`} className="link" style={{ whiteSpace: "normal" }}>
                  Back to claim {claimName}
                </Link>
              </section>
            </aside>
          ) : null}
        </div>
      )}
    </div>
  );
}
