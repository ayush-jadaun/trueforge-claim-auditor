// The "New chat" screens: pick what to talk about, then start.
//
// One click is enough. A claim that has not been audited has an Audit button on its own row; anything else opens a
// short brief with the next step as a button and a few questions that fit that claim or policy. There is no
// "select a row, then find the send arrow" step.
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { inr, plural } from "../lib/format.js";
import { toneFromStatusLabel } from "../lib/labels.js";
import { EMAIL, canEmail, claimStarters, policyStarters } from "../lib/prompts.js";
import { claimSub, isEstimate } from "../lib/runs.js";
import { Icon } from "../components/Icons.jsx";
import { Empty, MoneyText, Pill, Skeleton } from "../components/ui.jsx";

export const policyTitle = (p, fallback = "") => String((p && p.name) || fallback).replace(/^Synthetic /, "");
export const estimateInstruction = (caseId) => `Estimate what claim ${caseId} will pay before admission`;

const claimTone = (r) => (r.stage === "waiting_for_you" ? "warn" : r.stage === "with_insurer" || r.stage === "resolved" ? "ok" : toneFromStatusLabel(r.status_label));
const claimStatus = (r) => r.status_label || (r.audited ? "Audited" : "Not audited");

// ------------------------------------------------------------------ step 1: what to talk about
export function StartPage({ tab, setTab, rows, rowsLoaded, policies, policiesLoading, policiesError, offline, approvalFor, busy, onAudit, onPickClaim, onPickPolicy, onUpload }) {
  const [q, setQ] = useState("");
  const needle = q.trim().toLowerCase();
  const shown = useMemo(() => rows.filter((r) => !needle || [r.claim_id, r.case_id, r.policy_name, r.status_label].some((v) => String(v || "").toLowerCase().includes(needle))), [rows, needle]);
  const waiting = rows.filter((r) => r.stage === "waiting_for_you").length;

  return (
    <div className="start fade-in">
      <header className="start-head">
        <h2>What should I check?</h2>
        <p>Audit a settled claim line by line against its policy, or ask what a policy covers. Every rupee comes from the rules engine, and nothing is sent without your OK.</p>
      </header>

      <div className="start-bar">
        <div className="seg" role="tablist" aria-label="What to talk about">
          <button role="tab" id="tab-claims" aria-selected={tab === "claims"} aria-controls="panel-start" onClick={() => setTab("claims")}>
            <Icon name="doc" size={15} />
            Claims {rows.length ? <span className="n">{rows.length}</span> : null}
          </button>
          <button role="tab" id="tab-policies" aria-selected={tab === "policies"} aria-controls="panel-start" onClick={() => setTab("policies")}>
            <Icon name="shield" size={15} />
            Policies {policies.length ? <span className="n">{policies.length}</span> : null}
          </button>
        </div>
        {tab === "claims" && rows.length > 6 ? (
          <label className="search-box" style={{ flex: "1 1 200px", maxWidth: 280 }}>
            <Icon name="search" size={15} stroke="var(--muted)" />
            <span className="sr">Search claims</span>
            <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setQ("")} placeholder="Search claims" />
            {q ? (
              <button type="button" className="search-clear" aria-label="Clear search" onClick={() => setQ("")}>
                <Icon name="x" size={11} width={2.6} />
              </button>
            ) : null}
          </label>
        ) : null}
        {tab === "claims" && waiting ? <span className="h-sub">{plural(waiting, "claim")} waiting for you</span> : null}
        {tab === "claims" && onUpload ? (
          <button type="button" className="btn btn-outline btn-md" style={{ marginLeft: waiting ? 0 : "auto" }} disabled={offline} onClick={onUpload}>
            <Icon name="upload" size={15} />
            Upload claim
          </button>
        ) : null}
      </div>

      <div id="panel-start" role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === "claims" ? (
          shown.length ? (
            <ul className="subject-list">
              {shown.map((r) => (
                <ClaimRow key={r.case_id} r={r} approval={approvalFor(r.case_id)} busy={busy} onOpen={() => onPickClaim(r.case_id)} onAudit={() => onAudit(r)} />
              ))}
            </ul>
          ) : !rowsLoaded && !offline ? (
            <div className="stack" style={{ gap: 8 }}>
              <Skeleton h={60} r={12} />
              <Skeleton h={60} r={12} />
              <Skeleton h={60} r={12} />
            </div>
          ) : (
            <Empty title={offline ? "Claims aren't available" : needle ? "No claims match" : "No claims yet"}>
              {offline ? "Your claims show here once the launcher is running." : needle ? "Try a different search." : "Upload a claim, or put its folder under cases/, and it shows up here."}
            </Empty>
          )
        ) : policies.length ? (
          <PolicyTable policies={policies} onPick={onPickPolicy} />
        ) : policiesLoading ? (
          <div className="stack" style={{ gap: 8 }}>
            <Skeleton h={52} r={10} />
            <Skeleton h={52} r={10} />
            <Skeleton h={52} r={10} />
          </div>
        ) : (
          <Empty title={offline ? "Policies aren't available" : policiesError ? "Couldn't load the policies" : "No policies found"}>
            {offline ? "Your policies show here once the launcher is running." : policiesError ? "Restart the launcher (python -m claimaudit.server) and refresh this page." : "Import a policy wording to ask about it."}
          </Empty>
        )}
      </div>
    </div>
  );
}

function ClaimRow({ r, approval, busy, onOpen, onAudit }) {
  const name = r.claim_id || r.case_id;
  const estimate = isEstimate(r);
  return (
    <li className="subject">
      <button type="button" className="subject-main" onClick={onOpen} title={`Ask about ${name}`}>
        <span className="subject-text">
          <b>{name}</b>
          <small>{claimSub(r)}</small>
        </span>
        <Pill tone={claimTone(r)}>{claimStatus(r)}</Pill>
      </button>
      {approval ? (
        <Link className="btn btn-primary btn-sm" to={`/approvals/${encodeURIComponent(approval.id)}`}>
          Review
        </Link>
      ) : !r.audited ? (
        <button type="button" className="btn btn-primary btn-sm" disabled={!!busy} onClick={onAudit}>
          {busy === r.case_id ? "Starting…" : estimate ? "Estimate" : "Audit"}
        </button>
      ) : (
        <button type="button" className="btn btn-outline btn-sm" onClick={onOpen}>
          Ask
        </button>
      )}
    </li>
  );
}

function PolicyStatus({ p }) {
  if (!p || p.to_question === undefined) return null;
  return p.to_question ? <span className="pill pill-warn sm">{plural(p.to_question, "clause")} to question</span> : <span className="pill pill-ok sm">No flagged clauses</span>;
}

function PolicyFacts({ p }) {
  if (!p || (!p.room && !p.copay)) return null;
  return (
    <dl className="pcard-facts">
      <div>
        <dt>Room rent</dt>
        <dd>{p.room}</dd>
      </div>
      <div>
        <dt>Co-pay</dt>
        <dd>{p.copay}</dd>
      </div>
      <div>
        <dt>Sub-limits</dt>
        <dd>{p.sub_limits ? p.sub_limits : "None"}</dd>
      </div>
    </dl>
  );
}

/** The policies side by side: what someone choosing between them compares. A row opens that policy's brief. */
function PolicyTable({ policies, onPick }) {
  return (
    <div className="policy-table-wrap">
      <table className="t policy-table">
        <thead>
          <tr>
            <th scope="col">Policy</th>
            <th scope="col">Room rent</th>
            <th scope="col">Co-pay</th>
            <th scope="col" className="r">Sub-limits</th>
            <th scope="col" title="Clauses that conflict with an IRDAI rule BimaAudit checks">IRDAI check</th>
            <th scope="col">
              <span className="sr">Open</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {policies.map((p) => (
            <tr key={p.id} className="hoverable" onClick={() => onPick(p.id)}>
              <th scope="row">
                <span className="policy-name">{policyTitle(p)}</span>
                <span className="policy-sub">
                  {p.insurer || "Imported policy"}
                  {p.wording_pdf ? "" : ", rule summary only"}
                </span>
              </th>
              <td>{p.room || "No limit"}</td>
              <td>{p.copay || "None"}</td>
              <td className="r money">{p.sub_limits || 0}</td>
              <td>
                {p.to_question ? (
                  <span className="policy-flag">
                    <Icon name="warn" size={14} width={2.2} />
                    {plural(p.to_question, "clause")} flagged
                  </span>
                ) : (
                  <span className="muted">None flagged</span>
                )}
              </td>
              <td className="r">
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  onClick={(e) => {
                    e.stopPropagation();
                    onPick(p.id);
                  }}
                >
                  Ask
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ------------------------------------------------------------------ step 2: the brief for the chosen claim or policy
function Starters({ items, disabled, onAsk, title }) {
  if (!items.length) return null;
  return (
    <section className="starters" aria-label={title}>
      <h3>{title}</h3>
      <div className="starter-grid">
        {items.map((s) => (
          <button key={s.text} type="button" className="starter" disabled={disabled} onClick={() => onAsk(s.text)}>
            <Icon name={s.icon || "q"} size={16} width={1.9} />
            <span>{s.text}</span>
            <Icon name="go" size={14} width={2.2} className="starter-go" />
          </button>
        ))}
      </div>
    </section>
  );
}

export function ClaimBrief({ row, caseId, plain, res, loading, approval, starting, canSend, onBack, onAudit, onAsk }) {
  const name = (row && row.claim_id) || caseId;
  const estimate = !!row && isEstimate(row);
  const m = (plain && plain.money) || null;
  const next = plain && (plain.next || []).find((n) => n.recommended);
  const sent = !!(res && (res.actions || []).some((a) => a.kind === "insurer"));
  const starters = claimStarters({ row: row || { case_id: caseId }, plain, res });
  return (
    <div className="brief fade-in">
      <button type="button" className="link-btn" onClick={onBack}>
        <Icon name="back" size={14} width={2.2} />
        All claims
      </button>
      <section className="brief-card">
        <div className="brief-head">
          <div className="subject-text">
            <b>{name}</b>
            <small>{row ? claimSub(row) : caseId}</small>
          </div>
          {row ? <Pill tone={claimTone(row)}>{claimStatus(row)}</Pill> : null}
        </div>
        {loading && !plain ? (
          <Skeleton h={54} r={10} />
        ) : plain ? (
          <>
            <p className="brief-line">
              <b>
                <MoneyText text={plain.headline} className={plain.verdict === "underpaid" ? "owed-fig" : ""} />
              </b>{" "}
              <MoneyText text={plain.summary} />
            </p>
            {m && m.billed !== undefined && m.billed !== null && m.you_pay === undefined ? (
              <div className="money-strip brief-money">
                <div>
                  <div className="k">Billed</div>
                  <div className="v">{inr(m.billed)}</div>
                </div>
                <div>
                  <div className="k">Policy allows</div>
                  <div className="v">{inr(m.allows)}</div>
                </div>
                <div>
                  <div className="k">Insurer paid</div>
                  <div className="v">{inr(m.paid)}</div>
                </div>
                <div className="owed">
                  <div className="k">You're owed</div>
                  <div className="v">{inr(m.owed)}</div>
                </div>
              </div>
            ) : null}
          </>
        ) : (
          <p className="brief-line">
            {estimate
              ? "This is a hospital quote. I'll work out what the insurer would pay, what you would pay, and whether a different room saves you money."
              : "Not audited yet. I'll read the bill and the insurer's letter, and the rules engine works out what should have been paid, line by line."}
          </p>
        )}
        <div className="brief-actions">
          {approval ? (
            <Link className="btn btn-primary btn-md" to={`/approvals/${encodeURIComponent(approval.id)}`}>
              Review what is waiting for you
            </Link>
          ) : !plain ? (
            <button type="button" className="btn btn-primary btn-md" disabled={!canSend} onClick={onAudit}>
              {starting ? <span className="spin" /> : <Icon name="play" size={13} fill="fill" />}
              {starting ? "Starting…" : estimate ? "Estimate what I'll pay" : "Audit this claim"}
            </button>
          ) : next && !sent ? (
            <button type="button" className="btn btn-primary btn-md" disabled={!canSend} onClick={() => onAsk(next.instruction, next.label)}>
              <MoneyText text={next.label} />
            </button>
          ) : null}
          {plain ? (
            <Link className="btn btn-outline btn-md" to={`/claims/${encodeURIComponent(caseId)}`}>
              Open the full audit
            </Link>
          ) : null}
          {next && next.sub && !approval && !sent ? <span className="brief-note">{next.sub}</span> : null}
        </div>
        {canEmail(plain) ? (
          <div className="brief-write">
            <span className="brief-write-k">
              <Icon name="mail" size={15} width={1.9} />
              Write to them
            </span>
            <button type="button" className="btn btn-outline btn-sm" disabled={!canSend} onClick={() => onAsk(EMAIL.hospital)}>
              Email the hospital
            </button>
            <button type="button" className="btn btn-outline btn-sm" disabled={!canSend} onClick={() => onAsk(EMAIL.insurer)}>
              Email the insurer
            </button>
            <span className="brief-note">I draft it from the audit. You read it, change it, and approve before it is sent. Or type your own, such as "Email the hospital about row 3".</span>
          </div>
        ) : null}
      </section>
      <Starters items={starters} disabled={!canSend} onAsk={onAsk} title={plain ? "Or ask about it" : "Or tell me what looks wrong"} />
    </div>
  );
}

export function PolicyBrief({ policy, policyId, loading, canSend, onBack, onAsk }) {
  return (
    <div className="brief fade-in">
      <button type="button" className="link-btn" onClick={onBack}>
        <Icon name="back" size={14} width={2.2} />
        All policies
      </button>
      <section className="brief-card">
        <div className="brief-head">
          <div className="subject-text">
            {loading ? <Skeleton w={180} h={24} r={6} /> : <b>{policyTitle(policy, policyId)}</b>}
            <small>{(policy && policy.insurer) || "Policy"}</small>
          </div>
          <PolicyStatus p={policy} />
        </div>
        <p className="brief-line">I answer from this policy's own clauses and cite each one, so you can check every answer. This chat only reads the policy; nothing is sent anywhere.</p>
        <PolicyFacts p={policy} />
        <div className="brief-actions">
          <Link className="btn btn-outline btn-md" to={`/policy/${encodeURIComponent(policyId)}`}>
            Read the wording
          </Link>
        </div>
      </section>
      <Starters items={policyStarters(policy)} disabled={!canSend} onAsk={onAsk} title="Ask about this policy" />
    </div>
  );
}

// ------------------------------------------------------------------ right rail
export function HowItWorks() {
  return (
    <aside className="rail" aria-label="How it works">
      <section>
        <h2>How it works</h2>
        <ol className="pc-steps">
          <li>
            <b>Pick a claim or a policy</b>
            <span className="muted">A new claim can be audited straight from the list.</span>
          </li>
          <li>
            <b>Ask, or take the suggested step</b>
            <span className="muted">The suggestions fit that claim or policy.</span>
          </li>
          <li>
            <b>Approve before anything is sent</b>
            <span className="muted">Letters and saved changes wait for you.</span>
          </li>
        </ol>
      </section>
      <section>
        <h2>Good to know</h2>
        <span className="muted">Each chat is about one claim or one policy and uses only its files. Every ₹ figure comes from the rules engine, not the AI.</span>
      </section>
    </aside>
  );
}

const POLICY_CAN = [
  ["search", "Whether something is covered, any exclusion or waiting period"],
  ["room", "Room and ICU rent limits, and which room to pick"],
  ["pct", "Co-pay, sub-limits and the documents you need"],
  ["shield", "Clauses you can question under IRDAI rules"],
  ["bulb", "What an insurance term means"],
];

export function PolicyRail({ policy, policyId }) {
  return (
    <aside className="rail" aria-label="Policy">
      <div className="rail-head">
        <span className="lbl">This policy</span>
        <b>{policyTitle(policy, policyId)}</b>
        <span>{(policy && policy.insurer) || policyId}</span>
      </div>
      <section>
        <h2>What I can check</h2>
        <ul className="rail-list">
          {POLICY_CAN.map(([icon, text]) => (
            <li key={text}>
              <Icon name={icon} size={15} width={1.9} />
              <span>{text}</span>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h2>Good to know</h2>
        <span className="muted">This chat can only read this policy. It has no access to claims, letters or other chats, and it sends nothing.</span>
        <Link to={`/policy/${encodeURIComponent(policyId)}`} className="link">
          Read the full policy wording
        </Link>
      </section>
    </aside>
  );
}
