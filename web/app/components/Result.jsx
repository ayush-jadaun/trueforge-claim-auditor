"use client";

import { useState } from "react";
import { ACTION_KIND, ACTIONS, ago, money } from "./format";

function Kpi({ label, item, highlight }) {
  if (!item) return null;
  return (
    <div className={`kpi${highlight ? " hl" : ""}`} title={item.source}>
      <div className="k">{label}</div>
      <div className="v">{money(item.value)}</div>
      <div className="s">{item.source}</div>
    </div>
  );
}

function Lines({ lines }) {
  return (
    <div className="tablewrap">
      <table>
        <thead>
          <tr><th>Row</th><th>Item</th><th className="num">Billed</th><th className="num">Allowed</th><th className="num">Cut</th><th>Why (policy clause)</th></tr>
        </thead>
        <tbody>
          {lines.map((l) => (
            <tr key={l.row} className={l.deduction > 0 ? "cut" : ""}>
              <td>{l.row}</td>
              <td>{l.description}<span className="src">{l.category}</span></td>
              <td className="num">{money(l.billed)}</td>
              <td className="num">{money(l.admissible)}</td>
              <td className="num">{l.deduction > 0 ? money(l.deduction) : "—"}</td>
              <td>{l.reason || "paid in full"}{l.clause && <span className="src">{l.clause}</span>}<span className="src">{l.source}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const VERDICT = {
  agreed: ["Agreed", "good"], over_deducted: ["Cut too much", "bad"], under_deducted: ["Cut less than allowed", "info"],
};

function Letter({ st }) {
  return (
    <>
      <div className="row" style={{ marginBottom: 10 }}>
        <span className="badge info">Insurer decision: {st.decision.replace("_", " ")}</span>
        <span className="meta">Total paid {money(st.total_paid)}</span>
        {st.over_deducted_total > 0 && <span className="badge bad">Over-deducted {money(st.over_deducted_total)}</span>}
      </div>
      {st.rejection_reason && <div className="callout warn">Rejection reason given: <b>{st.rejection_reason}</b></div>}
      {(st.lines?.length > 0 || st.claim_level?.length > 0) && <div className="tablewrap">
        <table>
          <thead>
            <tr><th>Row</th><th>Item</th><th className="num">Insurer paid</th><th className="num">Policy allows</th><th>Insurer's reason</th><th>Verdict</th></tr>
          </thead>
          <tbody>
            {(st.lines || []).map((l) => {
              const [label, tone] = VERDICT[l.verdict] || [l.verdict, "info"];
              return (
                <tr key={l.bill_row} className={l.verdict === "over_deducted" ? "over" : ""}>
                  <td>{l.bill_row}</td>
                  <td>{l.description}</td>
                  <td className="num">{money(l.insurer_paid)}</td>
                  <td className="num">{money(l.ours)}</td>
                  <td>{l.reason_code || "—"}<span className="src">{l.insurer_clause}</span></td>
                  <td><span className={`badge ${tone}`}>{label}</span>{l.over_deducted > 0 && <span className="src">by {money(l.over_deducted)}</span>}</td>
                </tr>
              );
            })}
            {(st.claim_level || []).map((c, i) => (
              <tr key={`c${i}`}>
                <td>claim</td><td>{c.description}</td>
                <td className="num">−{money(c.insurer_deducted)}</td><td className="num">−{money(c.ours)}</td>
                <td>{c.reason_code}<span className="src">{c.insurer_clause}</span></td>
                <td><span className={`badge ${(VERDICT[c.verdict] || ["", "info"])[1]}`}>{(VERDICT[c.verdict] || [c.verdict])[0]}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>}
    </>
  );
}

function Rights({ res }) {
  return (
    <>
      {res.policy_challenge && <div className="callout warn">{res.policy_challenge}</div>}
      <ul style={{ paddingLeft: 18, margin: "8px 0" }}>
        {res.rights.map((r) => (
          <li key={r.rule} style={{ marginBottom: 10 }}>
            <span className="flag">{r.rule}</span> · <b>{r.title}</b>
            <div>{r.summary}</div>
            {r.why && <div className="meta">In this claim: {r.why}</div>}
            <div className="meta">{r.circular}{r.verified === false ? " · wording not yet verified against the circular" : ""}</div>
          </li>
        ))}
      </ul>
      <p className="meta">Possible grounds to question, not legal advice. The outcome depends on the insurer or the Insurance Ombudsman.</p>
    </>
  );
}

function Flags({ flags }) {
  return (
    <div className="tablewrap">
      <table>
        <thead><tr><th>Flag</th><th>Detail</th><th>Source</th></tr></thead>
        <tbody>
          {flags.map((f, i) => (
            <tr key={i}><td className="flag">{f.flag}</td><td>{f.detail}{f.fix && <span className="src">Fix: {f.fix}</span>}</td><td className="meta">{f.source}{f.rule ? ` · ${f.rule}` : ""}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Actions({ actions }) {
  if (!actions.length) return <p className="meta">Nothing has been sent for this case.</p>;
  return actions.map((a) => (
    <div key={a.reference} style={{ marginBottom: 12 }}>
      <div className="row"><span className="badge good">Sent</span><b>{ACTION_KIND[a.kind] || a.kind}</b><span className="meta">{a.reference} · {ago(a.at)}</span></div>
      {a.text && <div className="letter" style={{ marginTop: 6 }}>{a.text}</div>}
    </div>
  ));
}

export default function Result({ data }) {
  const [tab, setTab] = useState("lines");
  if (!data) return <section className="panel"><div className="empty">Loading…</div></section>;
  const res = data.audit;
  if (!res) {
    return (
      <section className="panel">
        <div className="empty">
          <b>{data.case_id}</b> has not been audited yet.<br />Run it and the result appears here (it is read from the case's audit.json).
        </div>
      </section>
    );
  }
  const s = res.summary || {};
  const stopped = res.status !== "ok";
  const act = ACTIONS[res.recommended_action] || { label: res.recommended_action, tone: "info" };
  const tabs = [
    ["lines", "Line by line", res.lines?.length],
    res.settlement && ["letter", "Insurer's letter", res.settlement.lines?.length],
    res.rights?.length && ["rights", "Rules you can question", res.rights.length],
    ["flags", "Flags", res.flags.length],
    ["actions", "Actions taken", data.actions.length],
  ].filter(Boolean);
  const current = tabs.some((t) => t[0] === tab) ? tab : tabs[0][0];

  return (
    <section className="panel">
      <div className="verdict">
        <h2>
          {stopped ? "Audit stopped: input needs fixing"
            : s.shortfall?.value > 0 ? `Insurer underpaid by ${money(s.shortfall.value)}`
            : "insurer_paid" in s ? "Settlement matches the policy" : "Audit complete"}
        </h2>
        <span className={`badge ${stopped ? "bad" : act.tone}`}>{stopped ? "Stopped" : act.label}</span>
        <span className="meta">{res.case} · {res.policy} · audited {ago(data.mtime)}</span>
      </div>

      {stopped ? (
        <div className="error">The engine stopped instead of guessing. Fix the items below and run again.</div>
      ) : (
        <div className="kpis">
          <Kpi label="Billed" item={s.billed} />
          <Kpi label="Payable per policy" item={s.payable} />
          <Kpi label="Insurer paid" item={s.insurer_paid} />
          <Kpi label="Shortfall" item={s.shortfall} highlight={s.shortfall?.value > 0} />
          <Kpi label="Policy as written" item={s.payable_as_written} />
          <Kpi label="Difference to question" item={s.difference_to_question} highlight />
        </div>
      )}
      {res.missing_documents?.length > 0 && (
        <div className="callout warn">Missing documents: {res.missing_documents.map((d) => d.replaceAll("_", " ")).join(", ")}</div>
      )}

      <div className="tabs" role="tablist">
        {tabs.map(([id, label, n]) => (
          <button key={id} role="tab" className="tab" aria-selected={current === id} onClick={() => setTab(id)}>
            {label}{n ? <span className="n">{n}</span> : null}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {current === "lines" && (res.lines?.length ? <Lines lines={res.lines} /> : <p className="meta">No bill lines.</p>)}
        {current === "letter" && <Letter st={res.settlement} />}
        {current === "rights" && <Rights res={res} />}
        {current === "flags" && (res.flags.length ? <Flags flags={res.flags} /> : <p className="meta">No flags.</p>)}
        {current === "actions" && <Actions actions={data.actions} />}
      </div>
      <p className="foot">Every ₹ figure comes from the deterministic engine; hover a total to see how it was computed. Synthetic data only.</p>
    </section>
  );
}
