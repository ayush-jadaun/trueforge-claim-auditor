// Formatting only. Every amount shown comes from the API; nothing here computes a rupee figure.

const inr0 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const inr2 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function num(v) {
  if (v === null || v === undefined || v === "") return null;
  const n = typeof v === "number" ? v : Number(String(v).replace(/[,₹\s]/g, ""));
  return Number.isFinite(n) ? n : null;
}

/** ₹1,23,456 (Indian grouping). Paise are shown only when present, or always with {paise: true}. "—" for no value. */
export function inr(v, { paise = false } = {}) {
  const n = num(v);
  if (n === null) return "—";
  const sign = n < 0 ? "−" : "";
  const a = Math.abs(n);
  const hasPaise = Math.round(a * 100) % 100 !== 0;
  return `${sign}₹${paise || hasPaise ? inr2.format(a) : inr0.format(Math.round(a))}`;
}

/** Plain count with Indian grouping (rows, characters). */
export function count(v) {
  const n = num(v);
  return n === null ? "—" : inr0.format(n);
}

/** Accepts epoch seconds, epoch ms, ISO strings or Date. */
export function toDate(ts) {
  if (ts === null || ts === undefined || ts === "") return null;
  if (ts instanceof Date) return Number.isNaN(ts.getTime()) ? null : ts;
  if (typeof ts === "number") return new Date(ts < 1e12 ? ts * 1000 : ts);
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** "just now", "2 min ago", "3 h ago", "5 days ago", then a date. */
export function ago(ts, now = Date.now()) {
  const d = toDate(ts);
  if (!d) return "";
  const s = Math.max(0, Math.round((now - d.getTime()) / 1000));
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  const days = Math.round(s / 86400);
  if (days < 30) return `${days} day${days === 1 ? "" : "s"} ago`;
  return shortDate(d);
}

export function shortDate(ts) {
  const d = toDate(ts);
  return d ? d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "";
}

export function plural(n, one, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

export function seconds(s) {
  const n = num(s);
  if (n === null) return "";
  return n < 60 ? `${n < 10 ? n.toFixed(1) : Math.round(n)}s` : `${Math.floor(n / 60)}m ${Math.round(n % 60)}s`;
}

/** Split text into parts, marking money figures (₹44,100 · Rs. 4,200 · INR 1,000 · 44,100/-) for highlighting. */
const MONEY = /(₹\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:lakhs?|crores?))?|\bRs\.?\s?\d[\d,]*(?:\.\d+)?|\bINR\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\/-)/g;
export function moneyParts(text) {
  const out = [];
  let last = 0;
  const s = String(text ?? "");
  for (const m of s.matchAll(MONEY)) {
    if (m.index > last) out.push({ text: s.slice(last, m.index) });
    out.push({ text: m[0], money: true, value: num(m[0].replace(/^(₹|Rs\.?|INR)\s?/i, "").replace(/\/-$/, "")) });
    last = m.index + m[0].length;
  }
  if (last < s.length) out.push({ text: s.slice(last) });
  return out;
}

/** "BASIC §4.3 If room rent …" -> "4.3" */
export function clauseNumber(clause) {
  const m = String(clause || "").match(/§\s*([\d]+(?:\.[\d]+)*)/);
  return m ? m[1] : null;
}

/** "0 9 * * *" -> "Every day at 09:00". Anything else is shown as written. */
export function cronText(cron, tz) {
  const m = String(cron || "").trim().match(/^(\d{1,2}) (\d{1,2}) \* \* \*$/);
  const zone = tz === "Asia/Kolkata" ? " IST" : tz ? ` ${tz}` : "";
  if (m) return `Every day at ${m[2].padStart(2, "0")}:${m[1].padStart(2, "0")}${zone}`;
  const h = String(cron || "").trim().match(/^(\d{1,2}) \* \* \* \*$/);
  if (h) return "Every hour";
  return cron || "";
}

const CASE_CONTEXT = "\n\n[Selected claim in the app:";

/**
 * The launcher appends a hidden context block to the model's first message ("\n\n[Selected claim in the app: <id>. …]",
 * claimaudit/launcher.py with_case_context). Drop it before showing the person's own words.
 */
export function stripCaseContext(text) {
  const s = String(text ?? "");
  const i = s.lastIndexOf(CASE_CONTEXT);
  if (i < 0 || !s.trimEnd().endsWith("]")) return s;
  return s.slice(0, i).trimEnd();
}

/** Session titles look like "Audit sample-normal · DeepSeek V4.1 Flash · try 1": keep the useful part. */
export function sessionLabel(title, caseId) {
  const t = String(title || "").split(" · ")[0].trim();
  if (t) return t;
  return caseId ? `Audit ${caseId}` : "Untitled chat";
}

export function initials(name) {
  return String(name || "")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join("");
}

/** "14:32" in the viewer's time zone (24-hour), or "" */
export function clockTime(ts) {
  const d = toDate(ts);
  if (!d) return "";
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** "96.4s" for a seconds figure read from a file; never rounds it into something else */
export function secs(v) {
  if (v === null || v === undefined || v === "" || !Number.isFinite(Number(v))) return "—";
  return `${Number(v)}s`;
}
