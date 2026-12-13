import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api.js";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { useDocumentTitle, useLoad } from "../lib/hooks.js";
import { ago, clauseNumber, inr, plural, shortDate } from "../lib/format.js";
import { CUT, VERDICT, toneFromStatusLabel } from "../lib/labels.js";
import { Icon } from "../components/Icons.jsx";
import { Empty, ErrorNote, MoneyText, Pill, RichText, Skeleton, SkeletonCard } from "../components/ui.jsx";
import { StatusBanners } from "../App.jsx";

const ICON = { room_rent_cap: "room", proportionate: "pie", copay: "pct" };
const cutIcon = (c) => (c.verdict === "too_much" ? "warn" : ICON[c.key] || (/prop/.test(c.key) ? "pie" : /room/.test(c.key) ? "room" : /co.?pay/.test(c.key) ? "pct" : "doc"));
const ACTION = { insurer: "Grievance to insurer", email: "Email to hospital", bima_bharosa: "Bima Bharosa complaint", ombudsman: "Ombudsman complaint" };

/** Highlight the phrase in a clause that the cut turns on (the bracketed exception, if any). */
function ClauseQuote({ clause }) {
  const text = String(clause || "").replace(/^[A-Z]+\s*§\s*[\d.]+\s*/, "");
  const m = text.match(/\(([^)]*not applied[^)]*)\)/i) || text.match(/\(([^)]+)\)/);
  if (!m) return <p>“{text}”</p>;
  const i = text.indexOf(m[0]);
  return (
    <p>
      “{text.slice(0, i)}
      <mark>{m[0]}</mark>
      {text.slice(i + m[0].length)}”
    </p>
  );
}

export default function Claim() {
  const { caseId } = useParams();
  const { hash } = useLocation();
  const navigate = useNavigate();
  const { approvals } = useAppData();
  const rows = useClaimRows();
  const row = rows.find((r) => r.case_id === caseId) || null;
  const res = useLoad(() => api.result(caseId), [caseId]);
  const [tab, setTab] = useState("why");
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState(null);
  const data = res.data;
  const audit = data && data.audit;
  const plain = data && data.plain;
  const pending = approvals.filter((a) => a.case_id === caseId);
  useDocumentTitle(`Claim ${(row && row.claim_id) || caseId}`);

  useEffect(() => {
    if (hash && data) document.getElementById(hash.slice(1))?.scrollIntoView({ block: "center" });
  }, [hash, data]);

  async function startAudit(instruction) {
    setStarting(true);
    setStartError(null);
    try {
      const r = await api.startRun(caseId, instruction || `Audit claim ${caseId}`);
      navigate(`/chat/${r.run_id}`);
    } catch (e) {
      if (e.status === 409 && e.body && e.body.run) navigate(`/chat/${e.body.run.run_id}`);
      else setStartError(e);
    } finally {
      setStarting(false);
    }
  }

  const name = (row && row.claim_id) || (audit && audit.case) || caseId;
  const grievanceNext = plain && (plain.next || []).find((n) => n.id === "grievance");

  return (
    <div className="page">
      <StatusBanners />
      <header className="topbar">
        <div className="topbar-in narrow" style={{ maxWidth: 1280 }}>
          <nav aria-label="Breadcrumb" className="crumbs">
            <Link to="/claims">Claims</Link>
            <span aria-hidden="true">/</span>
            <b>{name}</b>
          </nav>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            {plain && plain.policy ? (
              <Link to={`/policy/${plain.policy.id}?case=${caseId}`} className="btn btn-outline btn-sm" style={{ height: 36 }}>
                <Icon name="shield" size={15} />
                View policy
              </Link>
            ) : null}
            {pending.length ? (
              <Link to={`/approvals/${encodeURIComponent(pending[0].id)}`} className="btn btn-primary btn-sm" style={{ height: 36, padding: "0 14px" }}>
                Review {pending[0].kind_label.toLowerCase()}
              </Link>
            ) : grievanceNext && !(data.actions || []).some((x) => x.kind === "insurer") ? (
              <button className="btn btn-primary btn-sm" style={{ height: 36, padding: "0 14px" }} disabled={starting} onClick={() => startAudit(grievanceNext.instruction)}>
                Draft grievance
              </button>
            ) : null}
          </div>
        </div>
      </header>

      <main className="claim-wrap">
        {res.loading && !data ? (
          <>
            <Skeleton h={260} r={18} />
            <SkeletonCard lines={4} />
          </>
        ) : res.error && !data ? (
          <Empty title={res.error.status === 404 ? "No claim with that name" : "Couldn't load this claim"} action={<Link to="/claims">All claims</Link>}>
            {res.error.status === 404 ? `There is no folder cases/${caseId}.` : res.error.message}
          </Empty>
        ) : !audit ? (
          <div className="hero">
            <div className="metas">
              <span>{caseId}</span>
            </div>
            <h1>Not audited yet</h1>
            <p className="muted" style={{ fontSize: 16 }}>
              Ask the assistant to audit it. It reads the bill and the insurer's letter, and the rules engine works out every rupee.
            </p>
            <div className="row" style={{ gap: 8 }}>
              <button className="btn btn-primary" onClick={() => startAudit()} disabled={starting}>
                {starting ? "Starting…" : "Audit this claim"}
              </button>
              <Link className="btn btn-outline" to={`/?case=${caseId}`}>
                Open in the assistant
              </Link>
            </div>
            <ErrorNote error={startError} />
          </div>
        ) : (
          <ClaimBody caseId={caseId} data={data} audit={audit} plain={plain} row={row} pending={pending} tab={tab} setTab={setTab} />
        )}
      </main>
    </div>
  );
}

function ClaimBody({ caseId, data, audit, plain, row, pending, tab, setTab }) {
  const S = audit.summary || {};
  const val = (k) => (S[k] ? S[k].value : undefined);
  const m = (plain && plain.money) || { billed: val("billed"), allows: val("payable"), paid: val("insurer_paid"), owed: val("shortfall") };
  const cuts = (plain && plain.cuts) || [];
  const settle = audit.settlement || null;
  const lines = audit.lines || [];
  const copay = val("copay_pct");
  const verdict = plain && VERDICT[plain.verdict];
  const statusLabel = pending.length ? `${pending[0].kind_label} · waiting for you` : row && row.status_label;
  const owedBad = plain && plain.verdict === "underpaid";

  return (
    <>
      <section className="hero">
        <div className="row" style={{ justifyContent: "space-between", gap: 20, flexWrap: "wrap", alignItems: "flex-start" }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 8, maxWidth: 720 }}>
            <div className="metas">
              <span>{plain && plain.policy ? `${plain.policy.name} · ${plain.policy.insurer}` : audit.policy}</span>
              {plain && plain.facts && plain.facts.days ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span>Admitted {plural(plain.facts.days, "day")}</span>
                </>
              ) : null}
              {data.mtime ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span>Audited {ago(data.mtime)}</span>
                </>
              ) : null}
            </div>
            <h1>{plain ? <MoneyText text={plain.headline} /> : audit.status === "ok" ? "Audit finished" : "The audit stopped"}</h1>
            {plain ? <p style={{ fontSize: 16, lineHeight: 1.55, color: "var(--muted)" }}>{plain.summary}</p> : null}
          </div>
          {statusLabel ? (
            <Pill tone={pending.length ? "warn" : toneFromStatusLabel(statusLabel)} size="lg" dot={pending.length ? "var(--warn-dot)" : undefined}>
              {statusLabel}
            </Pill>
          ) : verdict ? (
            <Pill tone={verdict.tone} size="lg">
              {verdict.label}
            </Pill>
          ) : null}
        </div>
        {m.you_pay !== undefined && m.you_pay !== null ? (
          <div className="tiles">
            <div className="tile">
              <span className="k">Hospital quote</span>
              <span className="v">{inr(m.billed)}</span>
              <span className="s">before admission</span>
            </div>
            <div className="tile">
              <span className="k">Insurer would cover</span>
              <span className="v">{inr(m.allows)}</span>
              <span className="s">under your policy</span>
            </div>
            <div className="tile ok">
              <span className="k">You would pay</span>
              <span className="v">{inr(m.you_pay)}</span>
              <span className="s">from the rules engine</span>
            </div>
          </div>
        ) : (
        <div className="tiles">
          <div className="tile">
            <span className="k">Hospital billed</span>
            <span className="v">{inr(m.billed)}</span>
            <span className="s">{plural(lines.length, "bill row")}</span>
          </div>
          <div className="tile">
            <span className="k">Policy allows</span>
            <span className="v">{inr(m.allows)}</span>
            <span className="s">{copay ? `after ${copay}% co-pay` : "under your policy"}</span>
          </div>
          <div className="tile">
            <span className="k">Insurer paid</span>
            <span className="v">{inr(m.paid)}</span>
            <span className="s">{settle ? "settlement letter" : "claim form"}</span>
          </div>
          <div className={`tile${Number(m.owed) > 0 ? " ok" : ""}`}>
            <span className="k">You're owed</span>
            <span className="v">{inr(m.owed)}</span>
            <span className="s">allowed − paid</span>
          </div>
        </div>
        )}
        {m.you_pay !== undefined && m.you_pay !== null ? null : <WhereItWent money={m} cuts={cuts} />}
      </section>

      <div role="tablist" aria-label="Claim sections" className="tabs">
        {[
          ["why", "Why it was cut", cuts.length],
          ["lines", "Line by line", lines.length],
          settle ? ["letter", "Insurer's letter", null] : null,
          ["rights", "Your rights", (audit.rights || []).length],
          ["activity", "Activity", (data.actions || []).length || null],
        ]
          .filter(Boolean)
          .map(([k, label, n]) => (
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>
              {label}
              {n ? <span className="n">{n}</span> : null}
            </button>
          ))}
        <Link to="/escalations" role="tab" aria-selected="false" className="row" style={{ height: 42, padding: "0 14px", color: "var(--muted)", fontSize: 14, fontWeight: 500 }}>
          Escalation
        </Link>
      </div>

      {tab === "why" ? (
        <>
          <div className="cols">
            <div className="col-main">
              {cuts.length ? cuts.map((c) => <CutCard key={c.key} c={c} audit={audit} plain={plain} caseId={caseId} />) : plain ? <Empty title="Nothing was cut">Every line was paid as your policy allows.</Empty> : <FlagsFallback audit={audit} />}
            </div>
            <SideNext caseId={caseId} plain={plain} data={data} row={row} pending={pending} />
          </div>
          <LineTable audit={audit} />
        </>
      ) : tab === "lines" ? (
        <LineTable audit={audit} />
      ) : tab === "letter" ? (
        <InsurerLetter settle={settle} />
      ) : tab === "rights" ? (
        <Rights rights={audit.rights || []} />
      ) : (
        <Activity actions={data.actions || []} />
      )}
    </>
  );
}

function WhereItWent({ money, cuts }) {
  const billed = Number(money.billed);
  if (!billed) return null;
  const segs = [{ label: "Paid", amount: money.paid, color: "var(--forest)" }];
  if (Number(money.owed) > 0) segs.push({ label: "Owed to you", amount: money.owed, color: "var(--teal)" });
  for (const c of cuts) if (c.verdict === "correct" && Number(c.amount) > 0) segs.push({ label: c.label, amount: c.amount, color: /co.?pay/i.test(c.key + c.label) ? "var(--line-2)" : "var(--cut-bar)" });
  const pct = (a) => `${Math.max(0, Math.min(100, (Number(a) / billed) * 100))}%`;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <div className="row" style={{ justifyContent: "space-between", fontSize: 12, color: "var(--muted)" }}>
        <span>Where the {inr(money.billed)} went</span>
        <span className="mono">₹0 → {inr(money.billed)}</span>
      </div>
      <div className="bar" role="img" aria-label={segs.map((s) => `${s.label} ${inr(s.amount)}`).join("; ")}>
        {segs.map((s, i) => (
          <div key={i} style={{ width: pct(s.amount), background: s.color }} />
        ))}
      </div>
      <div className="legend">
        {segs.map((s, i) => (
          <span key={i}>
            <i style={{ background: s.color }} />
            {s.label} <span className="mono">{inr(s.amount)}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

function CutCard({ c, audit, plain, caseId }) {
  const v = CUT[c.verdict] || CUT.info;
  const bad = c.verdict === "too_much";
  const sec = clauseNumber(c.clause);
  const policyId = plain && plain.policy && plain.policy.id;
  const rowsSet = new Set(c.rows || []);
  const settleLines = ((audit.settlement && audit.settlement.lines) || []).filter((l) => rowsSet.has(l.bill_row));
  const auditLines = (audit.lines || []).filter((l) => rowsSet.has(l.row));
  const single = settleLines.length === 1 ? settleLines[0] : null;
  const policyName = plain && plain.policy ? plain.policy.name.replace(/^Synthetic /, "") : "";
  return (
    <article className={`cutcard${bad ? " bad" : ""}`} id={`cut-${c.key}`}>
      <div className="cutcard-top">
        <span className="cut-ico">
          <Icon name={cutIcon(c)} size={20} width={bad ? 2 : 1.9} />
        </span>
        <div style={{ flex: "1 1 300px", minWidth: 0, display: "flex", flexDirection: "column", gap: auditLines.length > 1 ? 10 : 6 }}>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <h2>{c.label}</h2>
            <Pill tone={v.tone}>{c.verdict === "correct" ? "Correct per policy" : v.label}</Pill>
          </div>
          {c.why ? (
            <p className="why">
              <MoneyText text={c.why} />
            </p>
          ) : null}
          {!bad && auditLines.length > 1 ? (
            <div className="rowbars">
              {auditLines.map((l) => (
                <div className="rowbar" key={l.row}>
                  <span>{l.description}</span>
                  <div className="track">
                    <div style={{ width: `${l.billed ? Math.max(0, Math.min(100, (l.admissible / l.billed) * 100)) : 0}%` }} />
                  </div>
                  <span className="mono" style={{ color: "var(--cut)" }}>
                    {inr(-l.deduction)}
                  </span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
        <div className="cut-amt">
          <span className="k">{bad ? "Wrongly cut" : /co.?pay/i.test(c.key) ? "Your share" : "Cut"}</span>
          <span className="v">{inr(c.amount)}</span>
        </div>
      </div>
      {bad && single ? (
        <div className="minitiles">
          <div>
            <div className="k">{single.description} billed</div>
            <div className="v">{inr(single.billed)}</div>
          </div>
          <div>
            <div className="k">Insurer paid</div>
            <div className="v">{inr(single.insurer_paid)}</div>
          </div>
          <div>
            <div className="k">Policy allows</div>
            <div className="v">{inr(single.ours)}</div>
          </div>
        </div>
      ) : null}
      {bad && c.clause ? (
        <div className="quote">
          <div className="row" style={{ justifyContent: "space-between", gap: 12, flexWrap: "wrap", fontSize: 12, color: "var(--muted)" }}>
            <span style={{ fontWeight: 600, letterSpacing: ".04em", textTransform: "uppercase" }}>
              From your policy{policyName ? ` · ${policyName}` : ""}
              {sec ? ` §${sec}` : ""}
            </span>
            {policyId ? (
              <Link to={`/policy/${policyId}?case=${caseId}${sec ? `#c-${sec}` : ""}`} className="row" style={{ fontWeight: 600, gap: 4 }}>
                Open in policy
                <Icon name="ext" size={13} width={2.2} />
              </Link>
            ) : null}
          </div>
          <ClauseQuote clause={c.clause} />
        </div>
      ) : null}
      <div className="cutcard-foot mono">
        <span>
          {[c.rows && c.rows.length ? `Bill row${c.rows.length > 1 ? "s" : ""} ${c.rows.join(", ")}` : null, single && single.reason_code ? `Settlement letter row ${single.bill_row} · reason "${single.reason_code}"` : null, sec ? `${policyName} §${sec}` : null, c.rule ? `Rule ${c.rule}` : null].filter(Boolean).join(" · ")}
        </span>
        {!bad && sec && policyId ? (
          <Link to={`/policy/${policyId}?case=${caseId}#c-${sec}`} style={{ fontWeight: 600, fontFamily: "var(--font)" }}>
            View clause §{sec}
          </Link>
        ) : null}
      </div>
    </article>
  );
}

function FlagsFallback({ audit }) {
  const flags = audit.flags || [];
  if (!flags.length) return <Empty title="No findings">The engine raised no flags for this claim.</Empty>;
  return (
    <div className="card card-pad">
      <h2>What the engine found</h2>
      {flags.map((f, i) => (
        <div key={i} style={{ fontSize: 14, lineHeight: 1.55 }}>
          <span className="mono" style={{ fontSize: 12, color: "var(--muted)" }}>
            {f.flag}
          </span>
          <div>{f.detail}</div>
        </div>
      ))}
    </div>
  );
}

function SideNext({ caseId, plain, data, row, pending }) {
  const sent = (data.actions || []).find((a) => a.kind === "insurer");
  const files = (plain && plain.facts && plain.facts.files) || [];
  const owed = plain && plain.money && plain.money.owed;
  const g = row && row.grievance;
  return (
    <aside className="col-side">
      <section className="card card-pad card-16">
        <h2>What happens next</h2>
        <ol className="steplist">
          <li>
            <span className="ring done">
              <Icon name="check" size={14} width={3} />
            </span>
            <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
              <b>Audit complete</b>
              <span className="sub">Every figure from the rules engine</span>
            </div>
          </li>
          <li>
            <span className={`ring${sent ? " done" : pending.length ? " now" : ""}`}>{sent ? <Icon name="check" size={14} width={3} /> : null}</span>
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <b>{sent ? "Grievance sent" : "You approve the grievance"}</b>
              <span className="sub">
                {sent ? (
                  <>
                    Reference <span className="mono">{sent.reference}</span>
                  </>
                ) : Number(owed) > 0 ? (
                  <>
                    Asks {plain.policy ? plain.policy.insurer.replace(/ Insurance Co\.?$/, "") : "the insurer"} for <span className="mono">{inr(owed)}</span>
                  </>
                ) : (
                  "Only if the audit finds an underpayment"
                )}
              </span>
              {pending.length ? (
                <Link to={`/approvals/${encodeURIComponent(pending[0].id)}`} className="btn btn-primary btn-sm" style={{ alignSelf: "flex-start", height: 34, borderRadius: 8 }}>
                  Read &amp; approve
                </Link>
              ) : null}
            </div>
          </li>
          <li>
            <span className={`ring${sent ? " next" : ""}`} />
            <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
              <b style={{ color: sent ? "var(--ink)" : "var(--muted)" }}>Insurer replies within 14 days</b>
              <span className="sub">{g && g.days_left !== null && g.days_left !== undefined ? `${plural(g.days_left, "day")} left` : "We'll track the clock for you"}</span>
            </div>
          </li>
          <li>
            <span className="ring" />
            <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
              <b style={{ color: "var(--muted)" }}>If refused: Bima Bharosa, then Ombudsman</b>
              <Link to="/escalations" className="sub" style={{ color: "var(--teal-ink)" }}>
                See the escalation plan
              </Link>
            </div>
          </li>
        </ol>
      </section>
      <section className="card card-pad card-16" style={{ gap: 12 }}>
        <h2>Documents</h2>
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {files.map((f) => (
            <div key={f} className="doclink">
              <span className="row" style={{ gap: 10 }}>
                <span className={`filebadge${/\.pdf$/i.test(f) ? " pdf" : ""}`}>{f.split(".").pop().toUpperCase()}</span>
                {/settlement/i.test(f) ? "Settlement letter" : /bill/i.test(f) ? "Hospital bill" : f}
              </span>
              <span style={{ fontSize: 12, color: "var(--muted)" }}>{/bill/i.test(f) && plain.facts.rows ? plural(plain.facts.rows, "row") : f}</span>
            </div>
          ))}
          {plain && plain.policy ? (
            <Link to={`/policy/${plain.policy.id}?case=${caseId}`} className="doclink">
              <span className="row" style={{ gap: 10 }}>
                <span className="filebadge pdf">PDF</span>Policy wording · {plain.policy.name.replace(/^Synthetic /, "")}
              </span>
              <span style={{ fontSize: 12, fontWeight: 600, color: "var(--teal-ink)" }}>View</span>
            </Link>
          ) : null}
        </div>
      </section>
      <p className="footnote">Possible grounds to question, not legal advice. Synthetic demo data.</p>
    </aside>
  );
}

function shortReason(l, s) {
  if (s && s.verdict === "over_deducted") return "not allowed by your policy";
  const r = (l && l.reason) || "";
  const sec = clauseNumber(l && l.clause);
  if (/^room rent/.test(r)) return `room cap${sec ? ` · §${sec}` : ""}`;
  const p = r.match(/= ([\d.]+) of billed/);
  if (/proportionate/.test(r)) return `${p ? Math.round(Number(p[1]) * 100) : ""}% proportionate${sec ? ` · §${sec}` : ""}`.trim();
  return r ? `${r}${sec ? ` · §${sec}` : ""}` : "";
}

function LineTable({ audit }) {
  const lines = audit.lines || [];
  const settle = audit.settlement;
  const byRow = new Map(((settle && settle.lines) || []).map((l) => [l.bill_row, l]));
  const S = audit.summary || {};
  const v = (k) => (S[k] ? S[k].value : undefined);
  return (
    <section className="card card-16" style={{ overflow: "hidden" }}>
      <div className="card-head" style={{ padding: "16px 20px" }}>
        <h2>Line by line — your bill{settle ? " vs the insurer's letter" : ""}</h2>
        <span style={{ fontSize: 13, color: "var(--muted)" }}>Hover any amount to see how it was computed</span>
      </div>
      <div style={{ overflowX: "auto" }}>
        <table className="t tight" style={{ minWidth: 900 }}>
          <thead>
            <tr>
              <th scope="col" style={{ width: "6%" }}>Row</th>
              <th scope="col" style={{ width: "24%" }}>Item</th>
              <th scope="col" className="num" style={{ width: "12%" }}>Billed</th>
              <th scope="col" className="num" style={{ width: "13%" }}>Policy allows</th>
              <th scope="col" className="num" style={{ width: "13%" }}>Insurer paid</th>
              <th scope="col" style={{ width: "32%" }}>Verdict</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((l) => {
              const s = byRow.get(l.row);
              const over = s && s.verdict === "over_deducted";
              const under = s && s.verdict === "under_deducted";
              return (
                <tr key={l.row} className={over ? "bad" : ""}>
                  <td className="mono dim">{l.row}</td>
                  <td style={over ? { fontWeight: 600 } : undefined}>
                    {l.description}
                    <div style={{ fontSize: 12, color: "var(--muted)", fontWeight: 400 }}>{String(l.category || "").replace(/_/g, " ").replace(/^./, (x) => x.toUpperCase())}</div>
                  </td>
                  <td className="num">{inr(l.billed)}</td>
                  <td className="num" title={l.reason || "payable in full under the policy"}>
                    {inr(l.admissible)}
                  </td>
                  <td className="num" style={over ? { color: "var(--cut)", fontWeight: 600 } : undefined} title={s ? [s.reason_code, s.insurer_clause].filter(Boolean).join(" · ") : undefined}>
                    {s ? inr(s.insurer_paid) : "—"}
                  </td>
                  <td>
                    {over ? (
                      <Pill tone="cut">Cut too much by {inr(s.over_deducted)}</Pill>
                    ) : under ? (
                      <Pill tone="neutral">Insurer cut less</Pill>
                    ) : Number(l.deduction) > 0 ? (
                      <Pill tone="ok">{s ? "Agreed" : "Cut per policy"}</Pill>
                    ) : (
                      <Pill tone="ok">Paid in full</Pill>
                    )}{" "}
                    <span style={{ fontSize: 13, color: "var(--muted)" }}>{Number(l.deduction) > 0 || over ? shortReason(l, s) : ""}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr>
              <td />
              <td>{v("copay_pct") ? `Before ${v("copay_pct")}% co-pay` : "Total"}</td>
              <td className="num">{inr(v("billed"))}</td>
              <td className="num">{inr(v("admissible_before_copay"))}</td>
              <td className="num" />
              <td style={{ fontWeight: 400, color: "var(--muted)", fontSize: 13 }}>
                {v("copay_pct") ? "After co-pay: " : ""}allowed {inr(v("payable"))} · paid {inr(v("insurer_paid"))}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  );
}

function InsurerLetter({ settle }) {
  return (
    <section className="card card-16" style={{ overflow: "hidden" }}>
      <div className="card-head" style={{ padding: "16px 20px" }}>
        <h2>What the insurer's letter says</h2>
        <span className="muted" style={{ fontSize: 13 }}>
          Decision: {String(settle.decision || "").replace(/_/g, " ")} · paid <span className="mono">{inr(settle.total_paid)}</span>
        </span>
      </div>
      <div style={{ overflowX: "auto" }}>
        <table className="t tight" style={{ minWidth: 820 }}>
          <thead>
            <tr>
              <th scope="col">Row</th>
              <th scope="col">Item</th>
              <th scope="col" className="num">Insurer cut</th>
              <th scope="col">Their reason</th>
              <th scope="col">Clause they cite</th>
            </tr>
          </thead>
          <tbody>
            {(settle.lines || []).map((l) => (
              <tr key={l.bill_row} className={l.verdict === "over_deducted" ? "bad" : ""}>
                <td className="mono dim">{l.bill_row}</td>
                <td>{l.description}</td>
                <td className="num">{inr(l.insurer_deducted)}</td>
                <td className="mono" style={{ fontSize: 12 }}>
                  {l.reason_code || "—"}
                </td>
                <td style={{ fontSize: 13 }}>{l.insurer_clause || "—"}</td>
              </tr>
            ))}
            {(settle.claim_level || []).map((l, i) => (
              <tr key={`c${i}`}>
                <td className="mono dim">—</td>
                <td>{l.description}</td>
                <td className="num">{inr(l.insurer_deducted)}</td>
                <td className="mono" style={{ fontSize: 12 }}>
                  {l.reason_code || "—"}
                </td>
                <td style={{ fontSize: 13 }}>
                  {l.insurer_clause || "—"}
                  {l.verdict === "under_deducted" ? <div className="muted">Your policy allows {inr(l.ours)} here; they took less.</div> : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {settle.rejection_reason ? (
        <div className="card-foot">
          <span>Rejection reason: {settle.rejection_reason}</span>
        </div>
      ) : null}
    </section>
  );
}

function Rights({ rights }) {
  if (!rights.length) return <Empty title="No regulator rule was broken">The insurer's cuts don't go against the IRDAI rules we check.</Empty>;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {rights.map((r) => (
        <article key={r.rule} className="card card-pad card-16">
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <h2 style={{ fontSize: 18 }}>{r.title}</h2>
            <Pill tone="cut">Your right</Pill>
          </div>
          <p style={{ fontSize: 15, lineHeight: 1.55, color: "var(--ink-2)" }}>{r.summary}</p>
          {r.why ? <p className="muted" style={{ fontSize: 14 }}>On this claim: {r.why}</p> : null}
          <span className="mono muted" style={{ fontSize: 12 }}>
            {r.circular} · Rule {r.rule}
          </span>
        </article>
      ))}
    </div>
  );
}

function Activity({ actions }) {
  if (!actions.length) return <Empty title="Nothing sent yet">Letters you approve show up here with their reference.</Empty>;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {actions.map((a, i) => (
        <article key={i} className="card card-16" style={{ overflow: "hidden" }}>
          <div className="card-head" style={{ padding: "14px 20px" }}>
            <span className="row" style={{ gap: 10 }}>
              <h2>{ACTION[a.kind] || a.kind}</h2>
              <Pill tone="ok">Sent</Pill>
            </span>
            <span className="muted" style={{ fontSize: 13 }}>
              <span className="mono">{a.reference}</span> · {shortDate(a.at)}
            </span>
          </div>
          {a.text ? (
            <div style={{ padding: "16px 20px" }}>
              <RichText text={a.text} className="prose" />
            </div>
          ) : null}
        </article>
      ))}
    </div>
  );
}
