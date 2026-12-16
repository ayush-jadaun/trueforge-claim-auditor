import { useState } from "react";
import { Link } from "react-router-dom";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { useDocumentTitle } from "../lib/hooks.js";
import { ago, inr } from "../lib/format.js";
import { toneFromStatusLabel } from "../lib/labels.js";
import { claimSub, isEstimate } from "../lib/runs.js";
import { Icon } from "../components/Icons.jsx";
import { Empty, Pill, Skeleton } from "../components/ui.jsx";
import { StatusBanners } from "../App.jsx";
import { ClaimsHeader, matchesSearch } from "./Claims.jsx";

const TAT = 14;
const LANES = [
  { id: "new", label: "New", dot: "var(--muted-2)", empty: "New claims show up here." },
  { id: "audited", label: "Audited", dot: "var(--forest)", empty: "Audited claims with nothing to send yet." },
  { id: "waiting_for_you", label: "Waiting for you", dot: "var(--warn-dot)", warn: true, empty: "Nothing is waiting for your OK." },
  { id: "with_insurer", label: "With insurer", dot: "#7CC4B8", empty: "Claims land here once a grievance is sent." },
  { id: "resolved", label: "Resolved", dot: "var(--teal)", empty: "Claims land here when the insurer pays or the Ombudsman decides." },
];

export default function Board() {
  useDocumentTitle("Board");
  const { approvals, claims, cases, launcherOk } = useAppData();
  const rows = useClaimRows();
  const [q, setQ] = useState("");
  const loaded = Array.isArray(claims) || cases.length > 0;
  const needle = q.trim().toLowerCase();
  const shown = rows.filter((r) => matchesSearch(r, needle));
  const byCase = {};
  for (const a of approvals) if (a.case_id && !byCase[a.case_id]) byCase[a.case_id] = a;

  return (
    <div className="page">
      <StatusBanners />
      <ClaimsHeader view="board" rows={rows} loaded={loaded} q={q} setQ={setQ} />
      <div className="board-wrap">
        {!loaded ? (
          launcherOk === false ? (
            <Empty title="Claims aren't available">Start the launcher to see your claims.</Empty>
          ) : (
            <div className="board">
              {LANES.map((l) => (
                <Skeleton key={l.id} h={220} r={14} />
              ))}
            </div>
          )
        ) : (
          <div className="board">
            {LANES.map((l) => {
              const items = shown.filter((r) => (r.stage || (r.audited ? "audited" : "new")) === l.id);
              return (
                <section key={l.id} aria-label={l.label} className={`lane${l.warn && items.length ? " warn" : ""}`}>
                  <div className="lane-head">
                    <span className="lane-title">
                      <span className="dot" style={{ background: l.dot }} />
                      {l.label}
                    </span>
                    <span className="n">{items.length}</span>
                  </div>
                  <div className="lane-body">
                    {items.length ? items.map((r) => <BoardCard key={r.case_id} r={r} approval={byCase[r.case_id]} />) : <div className="lane-empty">{needle ? "No match in this stage." : l.empty}</div>}
                  </div>
                </section>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

const owedOf = (r) => (r.owed !== null && r.owed !== undefined && Number(r.owed) > 0 ? Number(r.owed) : null);

/**
 * Every card has the same three parts, whatever its stage: the claim's name, one line about it, and a footer with
 * its state on the left and an amount or a time on the right.
 */
function BoardCard({ r, approval }) {
  const name = r.claim_id || r.case_id;
  const owed = owedOf(r);
  const amount = owed ? <span className="amt">{inr(owed)}</span> : null;

  if (r.stage === "waiting_for_you") {
    const to = approval ? `/approvals/${encodeURIComponent(approval.id)}` : `/claims/${encodeURIComponent(r.case_id)}`;
    return (
      <Link to={to} className="bcard warn">
        <span className="t1">{name}</span>
        <span className="t2">{approval ? `${approval.kind_label} · ${ago(approval.created_at)}` : r.status_label}</span>
        <div className="bcard-foot">
          <span className="act warn">
            {approval ? "Review" : "Open"}
            <Icon name="go" size={13} width={2.2} />
          </span>
          {amount}
        </div>
      </Link>
    );
  }
  if (r.stage === "with_insurer" && r.grievance) {
    const left = r.grievance.days_left;
    const used = typeof left === "number" ? Math.min(TAT, Math.max(0, TAT - left)) : null;
    return (
      <Link to="/escalations" className="bcard">
        <span className="t1">{name}</span>
        <span className="t2 mono-ref" title={r.grievance.reference}>
          Grievance {r.grievance.reference}
        </span>
        {used !== null ? (
          <div className="thin" aria-hidden="true">
            <div style={{ width: `${(used / TAT) * 100}%`, background: left <= 0 ? "var(--cut)" : "var(--teal)" }} />
          </div>
        ) : null}
        <div className="bcard-foot">
          <Pill size="sm" tone={typeof left === "number" && left <= 0 ? "cut" : "ok"}>{typeof left === "number" ? (left > 0 ? `Reply due in ${left} day${left === 1 ? "" : "s"}` : "Reply overdue") : "With insurer"}</Pill>
          {amount}
        </div>
      </Link>
    );
  }
  if (!r.audited) {
    const estimate = isEstimate(r);
    return (
      <Link to={`/?case=${encodeURIComponent(r.case_id)}`} className="bcard">
        <span className="t1">{name}</span>
        <span className="t2">{claimSub(r)}</span>
        <div className="bcard-foot">
          <span className="act">
            {estimate ? "Get the estimate" : "Audit this claim"}
            <Icon name="go" size={13} width={2.2} />
          </span>
        </div>
      </Link>
    );
  }
  return (
    <Link to={`/claims/${encodeURIComponent(r.case_id)}`} className="bcard">
      <span className="t1">{name}</span>
      <span className="t2">{claimSub(r)}</span>
      <div className="bcard-foot">
        <Pill size="sm" tone={r.stage === "resolved" ? "ok" : toneFromStatusLabel(r.status_label)} title={r.status_label || "Audited"}>{owed && /underpaid/i.test(r.status_label || "") ? "Underpaid" : r.status_label || "Audited"}</Pill>
        {amount || <span className="muted">{ago(r.updated_at)}</span>}
      </div>
    </Link>
  );
}
