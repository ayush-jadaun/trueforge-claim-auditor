// A government rule, shown as one: who issued it, its reference, whether it is in force, and a link to read it.
// Used wherever a rule appears (the chat, the claim, the policy), whether or not the rule was broken.
import { ruleLinks, ruleOutcome, ruleStatus } from "../lib/rules.js";
import { Icon } from "./Icons.jsx";
import { Pill } from "./ui.jsx";

export function GovRule({ rule }) {
  const status = ruleStatus(rule);
  const outcome = ruleOutcome(rule);
  const links = ruleLinks(rule);
  const reference = rule.circular || rule.reference || rule.citation;
  const conflicts = (rule.check && rule.check.conflicts) || (rule.detail ? [{ clause: rule.clause, detail: rule.detail }] : []);
  return (
    <article className="gov-rule">
      <div className="gov-rule-top">
        <span className="gov-issuer" title={rule.about || undefined}>
          <Icon name="gov" size={14} width={1.9} />
          {rule.issued_by || "Government rule"}
        </span>
        <Pill tone={status.tone}>{status.label}</Pill>
        {outcome ? <Pill tone={outcome.tone}>{outcome.label}</Pill> : null}
      </div>
      <h3>{rule.title}</h3>
      {rule.summary ? <p>{rule.summary}</p> : null}
      {rule.why ? <p className="gov-here">On this claim: {rule.why}</p> : null}
      {conflicts.map((c, i) => (
        <p key={i} className="gov-here">
          In this policy: {c.detail}
          {c.clause ? ` (${String(c.clause).split(/\s{2,}|: /)[0]})` : ""}
        </p>
      ))}
      <dl className="gov-ref">
        <div>
          <dt>Made by</dt>
          <dd>
            {rule.issuer || rule.issued_by}
            {rule.about ? <span className="muted"> · {rule.about}</span> : null}
          </dd>
        </div>
        {reference ? (
          <div>
            <dt>Reference</dt>
            <dd>{reference}</dd>
          </div>
        ) : null}
        {rule.official_source ? (
          <div>
            <dt>Published</dt>
            <dd>{rule.official_source}</dd>
          </div>
        ) : null}
      </dl>
      {links.length ? (
        <div className="gov-links">
          {links.map((l) => (
            <a key={l.href} href={l.href} target="_blank" rel="noreferrer noopener" className={l.official ? "gov-link official" : "gov-link"}>
              <Icon name="ext" size={13} width={2} />
              {l.label}
              <span className="host">{l.host}</span>
            </a>
          ))}
        </div>
      ) : null}
    </article>
  );
}

/** A titled group of rules. `note` says where they came from. Renders nothing for an empty list. */
export default function GovRules({ rules, title = "Government rules", note, compact = false }) {
  if (!rules || !rules.length) return null;
  return (
    <section className={`gov-rules${compact ? " compact" : ""}`} aria-label={title}>
      <header>
        <span className="gov-badge">
          <Icon name="gov" size={16} width={1.9} />
        </span>
        <div>
          <h2>{title}</h2>
          {note ? <p>{note}</p> : null}
        </div>
      </header>
      {rules.map((r) => (
        <GovRule key={r.id || r.rule} rule={r} />
      ))}
    </section>
  );
}
