import { Link } from "react-router-dom";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { useDocumentTitle, useLoad } from "../lib/hooks.js";
import { api } from "../lib/api.js";
import { ago, inr } from "../lib/format.js";
import { toneFromStatusLabel } from "../lib/labels.js";
import { claimSub, isEstimate } from "../lib/runs.js";
import { Icon } from "../components/Icons.jsx";
import { Empty, Pill, Skeleton } from "../components/ui.jsx";
import { StatusBanners } from "../App.jsx";
import { ViewSwitch } from "./Claims.jsx";

const TAT = 14;
const LANES = [
  { id: "new", label: "New", dot: "var(--muted-2)", empty: "New claim folders show up here." },
  { id: "audited", label: "Audited", dot: "var(--forest)", empty: "Audited claims with nothing to send yet." },
  { id: "waiting_for_you", label: "Waiting for you", dot: "var(--warn-dot)", warn: true, empty: "Nothing is waiting for your OK." },
  { id: "with_insurer", label: "With insurer", dot: "#7CC4B8", empty: "Claims land here once a grievance is sent." },
  { id: "resolved", label: "Resolved", dot: "var(--teal)", empty: "Claims land here when the insurer pays up or the Ombudsman decides." },
];

export default function Board() {
  useDocumentTitle("Board");
  const { approvals, claims, cases, launcherOk } = useAppData();
  const rows = useClaimRows();
  const ov = useLoad(() => api.overview(), [], { interval: 30000 });
  const loaded = Array.isArray(claims) || cases.length > 0;
  const byCase = {};
  for (const a of approvals) if (a.case_id && !byCase[a.case_id]) byCase[a.case_id] = a;
  const needYou = rows.filter((r) => r.stage === "waiting_for_you").length;

  return (
    <div className="page">
      <StatusBanners />
      <header className="topbar">
        <div className="topbar-in">
          <div style={{ display: "flex", flexDirection: "column" }}>
            <h1 className="h-title">Claims</h1>
            <span className="h-sub">
              {rows.length} claims
              {ov.data ? (
                <>
                  {" · "}
                  <span className="mono">{inr(ov.data.owed_total)}</span> you may be owed
                </>
              ) : null}
              {` · ${needYou} need you`}
            </span>
          </div>
          <div className="row" style={{ gap: 10 }}>
            <ViewSwitch active="board" />
            <Link to="/" className="btn btn-primary btn-md">
              <Icon name="plus" size={15} width={2.2} />
              New audit
            </Link>
          </div>
        </div>
      </header>
      <div className="board-wrap">
        {!loaded ? (
          launcherOk === false ? (
            <Empty title="Claims aren't available">Start the launcher to see your claims.</Empty>
          ) : (
            <div className="board">
              {LANES.map((l) => (
                <Skeleton key={l.id} h={180} r={14} />
              ))}
            </div>
          )
        ) : (
          <div className="board">
            {LANES.map((l) => {
              const items = rows.filter((r) => (r.stage || (r.audited ? "audited" : "new")) === l.id);
              return (
                <section key={l.id} aria-label={l.label} className={`lane${l.warn ? " warn" : ""}`}>
                  <div className="lane-head">
                    <span className="row" style={{ gap: 8 }}>
                      <span className="dot" style={{ background: l.dot }} />
                      {l.label}
                    </span>
                    <span className="mono" style={{ color: "var(--muted)" }}>{items.length}</span>
                  </div>
                  {items.length ? items.map((r) => <BoardCard key={r.case_id} r={r} approval={byCase[r.case_id]} />) : <div className="lane-empty">{l.empty}</div>}
                </section>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

function BoardCard({ r, approval }) {
  const name = r.claim_id || r.case_id;
  const owed = r.owed !== null && r.owed !== undefined && Number(r.owed) > 0;
  const head = (
    <div className="row" style={{ justifyContent: "space-between", gap: 8 }}>
      <span className="t1 ellipsis">{name}</span>
      {owed ? <span className="mono" style={{ fontWeight: 600, color: "var(--teal-ink)", fontSize: 13 }}>{inr(r.owed)}</span> : null}
    </div>
  );

  if (r.stage === "waiting_for_you") {
    const to = approval ? `/approvals/${encodeURIComponent(approval.id)}` : `/claims/${encodeURIComponent(r.case_id)}`;
    return (
      <Link to={to} className="bcard warn">
        {head}
        <span className="t2">{r.status_label}</span>
        <div className="row" style={{ justifyContent: "space-between", fontSize: 12 }}>
          <span className="act" style={{ color: "var(--warn)" }}>{approval ? `Approve ${String(approval.kind_label || "letter").toLowerCase()}` : "Open the claim"}</span>
          <span className="muted">{ago(approval ? approval.created_at : r.updated_at)}</span>
        </div>
      </Link>
    );
  }
  if (r.stage === "with_insurer" && r.grievance) {
    const left = r.grievance.days_left;
    const used = typeof left === "number" ? Math.min(TAT, Math.max(0, TAT - left)) : null;
    return (
      <Link to="/escalations" className="bcard">
        {head}
        <span className="t2">Grievance {r.grievance.reference} sent</span>
        {used !== null ? (
          <div className="thin" aria-hidden="true">
            <div style={{ width: `${(used / TAT) * 100}%`, background: left <= 0 ? "var(--cut)" : "var(--forest)" }} />
          </div>
        ) : null}
        <div className="row" style={{ justifyContent: "space-between", fontSize: 12 }}>
          <span className="muted">{typeof left === "number" ? (left > 0 ? `Reply due in ${left} day${left === 1 ? "" : "s"}` : "Reply overdue") : "Waiting for the insurer"}</span>
          {used !== null ? <span className="mono muted">{used}/{TAT}</span> : null}
        </div>
      </Link>
    );
  }
  if (!r.audited) {
    return (
      <Link to={`/?case=${encodeURIComponent(r.case_id)}`} className="bcard">
        <span className="t1">{name}</span>
        <span className="t2">{claimSub(r)}</span>
        <span className="act">{isEstimate(r) ? "Get estimate" : "Ask assistant to audit"}</span>
      </Link>
    );
  }
  return (
    <Link to={`/claims/${encodeURIComponent(r.case_id)}`} className="bcard">
      {head}
      <span className="t2">{claimSub(r)}</span>
      <span>
        <Pill tone={r.stage === "resolved" ? "ok" : toneFromStatusLabel(r.status_label)}>{r.status_label || "Audited"}</Pill>
      </span>
    </Link>
  );
}
