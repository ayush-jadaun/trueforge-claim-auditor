// Which other claim a chat message asks to audit (the launcher applies the same rule to the first message,
// claimaudit/launcher.py resolve_case). Only "audit/check ..." messages switch claims: a question that merely
// mentions another claim stays in this chat.
const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

export function claimToAudit(message, rows, current) {
  const text = String(message || "").toLowerCase();
  if (!/\b(audit|check)\b/.test(text)) return null;
  const named = new Set();
  for (const r of rows || []) {
    for (const name of [r.case_id, r.claim_id]) {
      if (!name) continue;
      const n = String(name).toLowerCase();
      const prefix = /[\d_-]/.test(n) ? "" : "(?:claim|case)\\s+";
      if (new RegExp(`(?<![\\w-])${prefix}${escape(n)}(?![\\w-])`).test(text)) named.add(r.case_id);
    }
  }
  if (named.size !== 1) return null;
  const [id] = named;
  return id === current ? null : id;
}
