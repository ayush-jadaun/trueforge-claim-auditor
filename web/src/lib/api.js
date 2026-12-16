// Launcher API client (section 3 of the plan). With ?mock=1 every call is answered from src/dev/fixtures.js.

export class ApiError extends Error {
  constructor(message, status, body) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

function flag(name, values) {
  if (typeof window === "undefined") return null;
  const q = new URLSearchParams(window.location.search).get(name);
  const key = `bimaaudit.${name}`;
  try {
    if (q !== null) {
      if (values.includes(q)) sessionStorage.setItem(key, q);
      else sessionStorage.removeItem(key);
    }
    return sessionStorage.getItem(key);
  } catch {
    return values.includes(q) ? q : null;
  }
}

export const isMock = () => flag("mock", ["1"]) === "1";
export const forcedTf = () => flag("tf", ["launcher", "sdk"]);

import { mockApi } from "../dev/fixtures.js";

let approvalCode = "";

// How the page asks for the launcher's approval code. The app installs its own dialog (components/CodePrompt.jsx);
// without one (tests, or before the app has mounted) it falls back to the browser's prompt.
let askApprovalCode = null;
export function setApprovalCodeAsker(fn) {
  askApprovalCode = typeof fn === "function" ? fn : null;
}
let asking = null; // one dialog at a time: a second approval made while it's open waits for the same answer
function askForCode() {
  asking ||= (async () => {
    try {
      const answer = askApprovalCode ? await askApprovalCode() : window.prompt("Enter the local web approval code shown in the launcher terminal");
      return String(answer || "").trim();
    } finally {
      asking = null;
    }
  })();
  return asking;
}

async function request(method, path, body) {
  if (isMock()) {
    return mockApi(method, path, body);
  }
  const headers = body !== undefined ? { "Content-Type": "application/json" } : {};
  const approving = method === "POST" && /^\/api\/sessions\/[^/]+\/approval$/.test(path);
  if (approving) {
    approvalCode ||= await askForCode();
    if (!approvalCode) throw new ApiError("Approval cancelled", 401, null);
    headers["X-Approval-Code"] = approvalCode;
  }
  let res;
  try {
    res = await fetch(path, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw new ApiError("Can't reach the launcher", 0, null);
  }
  let data = null;
  const text = await res.text();
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (approving && res.status === 401) approvalCode = "";
  if (!res.ok) {
    // Vite answers 500/502/504 itself when the launcher is down.
    const down = res.status >= 500 && !data;
    throw new ApiError(down ? "Can't reach the launcher" : (data && data.error) || `HTTP ${res.status}`, down ? 0 : res.status, data);
  }
  return data;
}

const enc = encodeURIComponent;

export const api = {
  health: () => request("GET", "/api/health"),
  config: () => request("GET", "/api/config"),
  cache: () => request("GET", "/api/cache"),
  cases: () => request("GET", "/api/cases"),
  // a new claim from the app: files = [{ name, data (base64) }], saved as cases/<case_id>/ (never over an existing claim)
  uploadCase: (case_id, files) => request("POST", "/api/cases", { case_id, files }),
  runs: () => request("GET", "/api/runs"),
  run: (id) => request("GET", `/api/runs/${enc(id)}`),
  startRun: (case_id, instruction, { fresh = false } = {}) => request("POST", "/api/runs", fresh ? { case_id, instruction, fresh: true } : { case_id, instruction }),
  routeTask: (instruction, policy_id, case_id) => request("POST", "/api/runs/route", { instruction, policy_id, case_id }),
  // fresh: skip a saved answer to the same question and ask the model again
  startPolicyRun: (policy_id, instruction, { fresh = false } = {}) => request("POST", "/api/runs", fresh ? { policy_id, instruction, fresh: true } : { policy_id, instruction }),
  policies: () => request("GET", "/api/policies"),
  retryRun: (id) => request("POST", `/api/runs/${enc(id)}/retry`, {}),
  result: (caseId) => request("GET", `/api/result/${enc(caseId)}`),
  billPreview: (caseId) => request("GET", `/api/bill-preview/${enc(caseId)}`),
  overview: () => request("GET", "/api/overview"),
  portfolio: () => request("GET", "/api/portfolio"),
  fanout: () => request("GET", "/api/fanout"),
  claims: () => request("GET", "/api/claims"),
  grievances: () => request("GET", "/api/grievances"),
  insurerReply: (caseId, body) => request("POST", `/api/cases/${enc(caseId)}/insurer-reply`, body),
  verify: (case_id, text, kind, extra) => request("POST", "/api/verify", { case_id, text, kind, ...(extra || {}) }),
  rules: (policy_id) => request("GET", policy_id ? `/api/rules?policy_id=${enc(policy_id)}` : "/api/rules"),
  policy: (id) => request("GET", `/api/policy/${enc(id)}`),
  approvals: () => request("GET", "/api/approvals"),
  // TrueForge fallbacks (3.8), used by the launcher adapter in src/tf/launcher.js
  sessions: (limit = 20) => request("GET", `/api/sessions?limit=${limit}`),
  sessionPending: (sid) => request("GET", `/api/sessions/${enc(sid)}/pending`),
  sessionApproval: (sid, body) => request("POST", `/api/sessions/${enc(sid)}/approval`, body),
  sessionAnswer: (sid, body) => request("POST", `/api/sessions/${enc(sid)}/answer`, body),
  sessionMessage: (sid, text) => request("POST", `/api/sessions/${enc(sid)}/messages`, { text }),
  schedules: () => request("GET", "/api/schedules"),
  scheduleRun: (name) => request("POST", `/api/schedules/${enc(name)}/run`, {}),
  scheduleRuns: (name) => request("GET", `/api/schedules/${enc(name)}/runs`),
};

export const MAX_MESSAGE = 300;
