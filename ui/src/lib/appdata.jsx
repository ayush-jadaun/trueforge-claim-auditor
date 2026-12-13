import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import { useLoad } from "./hooks.js";
import { TRUSTABLE, kindLabel } from "./labels.js";
import { tf } from "../tf/index.js";

const Ctx = createContext(null);

export function approvalId(a) {
  return `${a.session_id}~${a.tool_call_id}`;
}

function normApproval(a) {
  const args = a.arguments && typeof a.arguments === "object" ? a.arguments : {};
  const src = a.session && a.session.source;
  return {
    ...a,
    arguments: args,
    case_id: a.case_id || args.case_id || a.session?.metadata?.case_id || null,
    kind_label: a.kind_label || kindLabel(a),
    // the launcher says which tools can be trusted for a while; the SDK path falls back to the same fixed list
    trustable: typeof a.trustable === "boolean" ? a.trustable : TRUSTABLE.has(a.tool_name),
    from_schedule: typeof a.from_schedule === "boolean" ? a.from_schedule : !!(src && (src.type === "schedule" || src.schedule_id || src.scheduleId)),
    session_title: a.session_title || (a.session && a.session.title) || "",
    id: approvalId(a),
  };
}

/** Open approvals: the launcher's aggregate endpoint first, the adapter's own scan if that endpoint isn't there. */
export async function loadApprovals() {
  let list;
  try {
    list = await api.approvals();
  } catch (e) {
    // 0: launcher down; 502: the launcher reached TrueForge and it's down, so the SDK scan would fail the same way
    if (e.status === 0 || e.status === 502) throw e;
    list = await tf.allApprovals();
  }
  return (Array.isArray(list) ? list : []).map(normApproval).sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")));
}

export function AppDataProvider({ children }) {
  const health = useLoad(() => api.health(), [], { interval: 10000 });
  const tfPing = useLoad(() => tf.ping(), [], { interval: 15000 });
  const config = useLoad(() => api.config(), []);
  const approvals = useLoad(loadApprovals, [], { interval: 6000 });
  const claims = useLoad(() => api.claims(), [], { interval: 20000 });
  const cases = useLoad(() => api.cases(), [], { interval: 30000 });
  const sessions = useLoad(() => tf.listSessions({ limit: 12 }), [], { interval: 15000 });
  const [tfMode, setTfMode] = useState(tf.mode);
  useEffect(() => tf.onModeChange((m) => setTfMode(m)), []);

  const launcherDown = health.error && health.error.status === 0;
  const value = useMemo(
    () => ({
      launcherOk: health.data ? true : launcherDown ? false : null,
      tfOk: tfPing.data ? true : tfPing.error ? false : null,
      tfMode,
      config: config.data,
      approvals: approvals.data || [],
      approvalsLoading: approvals.loading,
      approvalsError: approvals.error,
      reloadApprovals: approvals.reload,
      claims: claims.data || null,
      claimsError: claims.error,
      reloadClaims: claims.reload,
      cases: cases.data || [],
      sessions: sessions.data || [],
      reloadSessions: sessions.reload,
      refreshAll: () => Promise.all([approvals.reload(), claims.reload(), sessions.reload()]),
    }),
    [health.data, launcherDown, tfPing.data, tfPing.error, tfMode, config.data, approvals.data, approvals.loading, approvals.error, claims.data, claims.error, cases.data, sessions.data] // eslint-disable-line react-hooks/exhaustive-deps
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useAppData = () => useContext(Ctx);

/** claim rows by case id; falls back to /api/cases when /api/claims isn't there yet */
export function useClaimRows() {
  const { claims, cases } = useAppData();
  return useMemo(() => {
    if (Array.isArray(claims)) return claims;
    return cases.map((c) => ({ case_id: c.case_id, claim_id: c.case_id, bill: c.bill, audited: c.audited, stage: c.audited ? "audited" : "new", status_label: c.audited ? "Audited" : "Not audited", verdict: null, billed: null, allows: null, paid: null, owed: null, policy_name: "", updated_at: null, grievance: null }));
  }, [claims, cases]);
}
