import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAppData, useClaimRows } from "../lib/appdata.jsx";
import { useDocumentTitle } from "../lib/hooks.js";
import { ago, inr, plural } from "../lib/format.js";
import { toneFromStatusLabel } from "../lib/labels.js";
import { claimSub, isEstimate, useStartRun } from "../lib/runs.js";
import { Icon } from "../components/Icons.jsx";
import { Empty, ErrorNote, Pill, Skeleton } from "../components/ui.jsx";
import { StatusBanners } from "../App.jsx";

const FILTERS = [
  { id: "all", label: "All", test: () => true },
  { id: "underpaid", label: "Underpaid", test: (r) => r.verdict === "underpaid" },
  { id: "needs", label: "Needs me", test: (r) => r.stage === "waiting_for_you" || (r.audited && r.verdict && r.verdict !== "underpaid" && r.verdict !== "correct" && r.stage === "audited") },
  { id: "new", label: "Not audited", test: (r) => !r.audited },
];

/**
 * The header of both claim views. Board and List share it word for word, so switching views never moves anything:
 * the same title, the same summary line, and the same controls in the same order.
 */
export function ClaimsHeader({ view, rows, loaded, q, setQ }) {
  const owed = rows.filter((r) => r.verdict === "underpaid" && Number(r.owed) > 0).reduce((s, r) => s + Number(r.owed), 0);
  const needYou = rows.filter((r) => r.stage === "waiting_for_you").length;
  return (
    <header className="topbar">
      <div className="topbar-in">
        <div className="topbar-title">
          <h1 className="h-title">Claims</h1>
          <span className="h-sub">
            {loaded ? (
              <>
                {plural(rows.length, "claim")} · <span className="money">{inr(owed)}</span> you may be owed · {needYou} {needYou === 1 ? "needs" : "need"} you
              </>
            ) : (
              "Loading…"
            )}
          </span>
        </div>
        <div className="topbar-actions">
          <ViewSwitch active={view} />
          <label className="search-box topbar-search">
            <Icon name="search" size={15} stroke="var(--muted)" />
            <span className="sr">Search claims</span>
            <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setQ("")} placeholder="Search claims or policies" />
            {q ? (
              <button type="button" className="search-clear" aria-label="Clear search" onClick={() => setQ("")}>
                <Icon name="x" size={11} width={2.6} />
              </button>
            ) : null}
          </label>
          <Link to="/" className="btn btn-primary btn-md">
            <Icon name="plus" size={15} width={2.2} />
            New audit
          </Link>
        </div>
      </div>
    </header>
  );
}

/** Whether a claim matches the header's search box. */
export const matchesSearch = (r, needle) => !needle || [r.claim_id, r.case_id, r.policy_name, r.status_label].some((s) => String(s || "").toLowerCase().includes(needle));

export function ViewSwitch({ active }) {
  return (
    <div className="seg" role="tablist" aria-label="View">
      <Link role="tab" aria-selected={active === "board"} to="/board">
        <Icon name="board" size={15} />
        Board
      </Link>
      <Link role="tab" aria-selected={active === "list"} to="/claims">
        <Icon name="list" size={15} />
        List
      </Link>
    </div>
  );
}

export default function Claims() {
  useDocumentTitle("Claims");
  const { claims, claimsError, cases, launcherOk } = useAppData();
  const rows = useClaimRows();
  const [params, setParams] = useSearchParams();
  const filter = FILTERS.find((f) => f.id === params.get("f")) || FILTERS[0];
  const [q, setQ] = useState("");
  const { start, busy, error } = useStartRun();
  const loaded = Array.isArray(claims) || cases.length > 0;

  const sorted = useMemo(() => [...rows].sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || ""))), [rows]);
  const needle = q.trim().toLowerCase();
  const shown = sorted.filter((r) => filter.test(r) && matchesSearch(r, needle));
  const newOnes = rows.filter((r) => !r.audited && !isEstimate(r));

  return (
    <div className="page">
      <StatusBanners />
      <ClaimsHeader view="list" rows={rows} loaded={loaded} q={q} setQ={setQ} />
      <main className="main">
        <ErrorNote error={error} prefix="Couldn't start the audit" />

        <section className="card" style={{ overflow: "hidden" }}>
          <div className="card-head">
            <div className="seg" role="tablist" aria-label="Filter claims">
              {FILTERS.map((f) => (
                <button key={f.id} role="tab" aria-selected={f.id === filter.id} onClick={() => setParams(f.id === "all" ? {} : { f: f.id }, { replace: true })}>
                  {f.label} <span className="n">{rows.filter(f.test).length}</span>
                </button>
              ))}
            </div>
            <div className="row" style={{ gap: 12 }}>
              <span className="h-sub">Sorted by last activity</span>
              <Link to="/batch" className="btn btn-outline btn-sm" aria-disabled={!newOnes.length} title={newOnes.length ? `Audit the ${plural(newOnes.length, "new claim")} in the batch inbox` : "No new claims to audit"}>
                <Icon name="play" size={12} fill="fill" />
                Run all new
              </Link>
            </div>
          </div>
          {!loaded ? (
            launcherOk === false ? (
              <div style={{ padding: 16 }}>
                <Empty title="Claims aren't available">Start the launcher to see your claims.</Empty>
              </div>
            ) : claimsError && claimsError.status !== 404 ? (
              <div style={{ padding: 16 }}>
                <ErrorNote error={claimsError} prefix="Couldn't load claims" />
              </div>
            ) : (
              <div style={{ padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
                <Skeleton h={44} />
                <Skeleton h={44} />
                <Skeleton h={44} />
              </div>
            )
          ) : shown.length ? (
            <div style={{ overflowX: "auto" }}>
              <table className="t" style={{ minWidth: 860 }}>
                <thead>
                  <tr>
                    <th scope="col" style={{ width: "26%" }}>Claim</th>
                    <th scope="col" className="r" style={{ width: "11%" }}>Billed</th>
                    <th scope="col" className="r" style={{ width: "12%" }}>Policy allows</th>
                    <th scope="col" className="r" style={{ width: "11%" }}>Insurer paid</th>
                    <th scope="col" className="r" style={{ width: "11%" }}>You're owed</th>
                    <th scope="col" style={{ width: "18%" }}>Status</th>
                    <th scope="col" style={{ width: "11%" }}>Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => (
                    <ClaimRow key={r.case_id} r={r} onRun={start} busy={busy} />
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div style={{ padding: 16 }}>
              <Empty title={needle ? "No claims match" : "Nothing here"}>{needle ? "Try a different search." : "No claims in this view right now."}</Empty>
            </div>
          )}
        </section>
        <p className="footnote">Every amount comes from the rules engine's audit of the bill, the policy and the insurer's letter.</p>
      </main>
    </div>
  );
}

function Money({ v, owed }) {
  const has = v !== null && v !== undefined;
  return (
    <td className="money r" style={{ color: !has ? "var(--muted-2)" : owed && Number(v) > 0 ? "var(--teal-ink)" : undefined, fontWeight: owed && has && Number(v) > 0 ? 600 : undefined }}>
      {has ? inr(v) : "—"}
    </td>
  );
}

function ClaimRow({ r, onRun, busy }) {
  const name = r.claim_id || r.case_id;
  const tone = r.stage === "with_insurer" || r.stage === "resolved" ? "ok" : toneFromStatusLabel(r.status_label);
  return (
    <tr className="hoverable">
      <th scope="row">
        <Link to={`/claims/${encodeURIComponent(r.case_id)}`} className="claim-cell" title={name}>
          <span>{name}</span>
          <span>{claimSub(r)}</span>
        </Link>
      </th>
      <Money v={r.billed} />
      <Money v={r.allows} />
      <Money v={r.paid} />
      <Money v={r.owed} owed />
      <td>
        <Pill tone={tone}>{r.status_label || (r.audited ? "Audited" : "Not audited")}</Pill>
      </td>
      <td>
        {r.audited ? (
          <span className="muted" style={{ fontSize: 13, whiteSpace: "nowrap" }}>{ago(r.updated_at) || "—"}</span>
        ) : (
          <button className="btn btn-outline btn-xs" onClick={() => onRun(r.case_id, isEstimate(r) ? `Estimate what claim ${r.case_id} will pay before admission` : undefined)} disabled={!!busy}>
            {busy === r.case_id ? "Starting…" : isEstimate(r) ? "Estimate" : "Run"}
          </button>
        )}
      </td>
    </tr>
  );
}
