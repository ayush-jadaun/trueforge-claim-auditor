// Government rules, as the app shows them: who made the rule, its reference, whether it is in force, and where to read
// it. The list comes from GET /api/rules (claimaudit/rights.py); nothing here decides whether a rule applies.
//
// A rule is shown whenever a tool looked it up, whether or not anyone broke it.
import { useEffect, useState } from "react";
import { api } from "./api.js";

export function hostOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

/** Where to read the rule: the issuing body's own publication first, then the copy its paragraph was checked against. */
export function ruleLinks(rule) {
  const out = [];
  const seen = new Set();
  const add = (href, label, official) => {
    if (!href || seen.has(href) || !/^https:\/\//.test(href)) return;
    seen.add(href);
    out.push({ href, label, host: hostOf(href), official });
  };
  add(rule.official_url, "Official text", true);
  add(rule.source_url, rule.official_url ? "Copy that was checked" : "Text that was checked", false);
  add(rule.supersession_url, "What replaced it", false);
  return out;
}

const longDate = (iso) => {
  const d = iso ? new Date(`${iso}T00:00:00`) : null;
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "";
};

/** In force, or kept as history. A superseded circular is never presented as a current rule. */
export function ruleStatus(rule) {
  if (rule.status === "superseded") return { label: "Superseded · shown as history", tone: "neutral" };
  const since = longDate(rule.applies_from);
  return { label: since ? `In force since ${since}` : "In force", tone: "ok" };
}

/** How this rule came out for the policy or claim on screen, or null when it was only looked up. */
export function ruleOutcome(rule) {
  if (rule.why) return { label: "Raised on this claim", tone: "cut" };
  const c = rule.check && rule.check.result;
  if (c === "conflict" || rule.detail) return { label: "This policy conflicts with it", tone: "cut" };
  if (c === "no_conflict") return { label: "This policy follows it", tone: "ok" };
  if (c === "per_claim") return { label: "Checked on each claim", tone: "neutral" };
  if (c === "information") return { label: "For your information", tone: "neutral" };
  return null;
}

const asList = (v) => (Array.isArray(v) ? v : []);

/**
 * The government rules a turn's tools returned, in the order they were found, each once.
 * steps: [{tool, response}] (web/src/tf/events.js). catalogue: GET /api/rules, or null while it loads.
 */
export function rulesFromSteps(steps, catalogue) {
  const byId = new Map(asList(catalogue && catalogue.rules).map((r) => [r.rule, r]));
  const docs = asList(catalogue && catalogue.documents);
  const out = new Map();
  const addRule = (entry, extra = {}) => {
    const id = typeof entry === "string" ? entry : entry && entry.rule;
    if (!id || !/^REG-[A-Z0-9-]+$/.test(id)) return;
    const known = byId.get(id);
    const own = typeof entry === "object" ? entry : {};
    if (!known && !own.title) return; // an id alone, with nothing to show for it
    const merged = { ...(known || {}), ...own, ...extra, check: undefined, ...(out.get(id) || {}) };
    out.set(id, { id, ...merged });
  };
  const addCitation = (text) => {
    const s = String(text || "");
    const doc = docs.find((d) => d.match && s.includes(d.match));
    if (!doc || out.has(doc.id)) return;
    out.set(doc.id, { ...doc, citation: s });
  };
  for (const step of asList(steps)) {
    const r = step && step.response;
    if (!r || typeof r !== "object" || r.error) continue;
    for (const s of asList(r.sources)) (s && s.rule ? addRule(s) : addCitation(s && s.citation));
    for (const c of [...asList(r.conflicts), ...asList(r.policy_conflicts)]) addRule(c);
    for (const x of [...asList(r.rules), ...asList(r.rights)]) addRule(x);
    for (const id of asList(r.rules_you_can_question)) addRule(id, { why: "The audit cites this rule in its grounds." });
    for (const route of asList(r.routes)) addCitation(route && route.rule);
    if (typeof r.rule === "string") addCitation(r.rule);
  }
  return [...out.values()];
}

let cached = null;

/** GET /api/rules once per page load (the list only changes when the server's rule file does). */
export function useRuleCatalogue() {
  const [data, setData] = useState(null);
  useEffect(() => {
    let live = true;
    cached = cached || api.rules().catch(() => null);
    cached.then((d) => {
      if (!d) cached = null; // let a later page try again
      if (live) setData(d);
    });
    return () => {
      live = false;
    };
  }, []);
  return data;
}
