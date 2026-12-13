import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { Icon } from "../components/Icons.jsx";
import { inr } from "../lib/format.js";
import { CLAIM, MONEY, SAMPLE_LABEL } from "./data.js";
import { EASE } from "./anim.js";

const H1 = ["Did your insurer pay less", "than your policy allows?"];
const MLink = motion.create(Link);

// The most telling lines of the sample audit, all engine figures. Rows 2-4 (nursing, surgeon, OT) are shown together,
// the way the engine groups them as one proportionate cut. Rows 6-7 were paid in full.
const ROWS = [
  { id: "room", name: "Room rent, 4 days", billed: 24000, paid: 12000, tag: "Follows §4.1" },
  { id: "assoc", name: "Nursing, surgeon, OT", billed: 34000, paid: 17000, tag: "Follows §4.3" },
  { id: "pharmacy", name: "Pharmacy", billed: 15000, paid: 7500, tag: `${inr(7500)} over`, bad: true },
  { id: "copay", name: "Co-pay 10%", billed: null, paid: 4150, tag: "Below limit", note: "taken" },
];

const DOCS = [
  ["Hospital bill", ["PDF", "CSV"]],
  ["Settlement letter", ["PDF", "CSV"]],
  ["Policy wording", ["PDF", "Built-in"]],
];

const TRUST = ["Rules engine works out every ₹", "Cites the clause and IRDAI rule", "Nothing sent without your OK"];

// Choreography in seconds: headline → lead/CTA → letter → card opens → scan → flag → connector → clause → result.
const T = { h1: 0.1, lead: 0.45, cta: 0.55, strip: 0.68, letter: 0.55, card: 0.85, scan: 1.35, scanDur: 0.8, flag: 2.0, clause: 2.1, line: 2.2, hl: 2.5, owed: 2.6 };
const tickAt = (i) => T.scan + 0.1 + i * 0.19;

function offsetIn(el, root) {
  let x = 0;
  let y = 0;
  let n = el;
  while (n && n !== root) {
    x += n.offsetLeft;
    y += n.offsetTop;
    n = n.offsetParent;
  }
  return { x, y, w: el.offsetWidth, h: el.offsetHeight };
}

function cssVar(name, fallback) {
  if (typeof window === "undefined") return fallback;
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

function Letter() {
  return (
    <div className="hs-letter" aria-hidden="true">
      <div className="hs-letter-head">
        <b>{CLAIM.insurer}</b>
        <span>Claim settlement advice</span>
      </div>
      <div className="hs-letter-body">
        <span className="hs-fake w80" />
        <span className="hs-fake w60" />
        <div className="hs-letter-rows mono">
          <span>Clause 4.1 room rent above 1% of SI</span>
          <span>12,000.00</span>
          <span>Clause 4.3 proportionate deduction</span>
          <span>17,000.00</span>
          <span>Clause 4.3 proportionate deduction</span>
          <span>7,500.00</span>
          <span>Clause 6.1 co-payment</span>
          <span>4,150.00</span>
          <span className="tot">Net payable</span>
          <span className="tot">37,350.00</span>
        </div>
        <span className="hs-fake w70" />
        <span className="hs-fake w40" />
      </div>
    </div>
  );
}

/** Hero (Motion only). A layered scene: the insurer's letter behind, the audit card in front, the flagged row tied by a
 * drawn line to the clause it breaks, and the result. Hover or focus the flagged row to replay the evidence. */
export default function Hero() {
  const reduce = useReducedMotion();
  const init = reduce ? false : undefined;
  const at = (delay, extra = {}) => ({ duration: 0.7, ease: EASE, delay, ...extra });

  const scene = useRef(null);
  const flagRow = useRef(null);
  const clause = useRef(null);
  const [path, setPath] = useState(null);
  const [hot, setHot] = useState(0);
  const [flagBg] = useState(() => cssVar("--cut-bg", "#f8ecea"));

  const measure = useCallback(() => {
    const root = scene.current;
    if (!root || !flagRow.current || !clause.current) return;
    if (getComputedStyle(root).getPropertyValue("--hs-link").trim() === "none") {
      setPath(null);
      return;
    }
    const r = offsetIn(flagRow.current, root);
    const c = offsetIn(clause.current, root);
    const x0 = r.x + r.w - 6;
    const y0 = r.y + r.h / 2;
    const x1 = Math.min(c.x + c.w - 32, x0 + 36);
    const y1 = c.y;
    const rad = 12;
    setPath({ d: `M ${x0} ${y0} H ${x1 - rad} Q ${x1} ${y0} ${x1} ${y0 + rad} V ${y1}`, x0, y0 });
  }, []);

  useLayoutEffect(() => {
    measure();
    const ro = new ResizeObserver(measure);
    if (scene.current) ro.observe(scene.current);
    let alive = true;
    document.fonts?.ready.then(() => alive && measure());
    return () => {
      alive = false;
      ro.disconnect();
    };
  }, [measure]);

  const replay = () => setHot((h) => h + 1);
  const hlDelay = hot ? 0.1 : reduce ? 0 : T.hl;

  return (
    <section className="ln-hero" aria-labelledby="h-hero">
      <div className="ln-in">
        <h1 id="h-hero" className="ln-h1 hs-h1">
          {H1.map((line, li) => (
            <span key={line}>
              {line.split(" ").map((w, wi) => (
                <span className="ln-mask hs-w" key={w + wi}>
                  <motion.span className="ln-mask-in" initial={init ?? { y: "106%" }} animate={{ y: 0 }} transition={at(T.h1 + li * 0.16 + wi * 0.045, { duration: 0.8 })}>
                    {w}
                  </motion.span>
                </span>
              ))}
              {li === 0 ? <br className="hs-br" /> : null}
            </span>
          ))}
        </h1>

        <div className="hs-grid">
          <div className="hs-copy">
            <motion.p className="ln-lead hs-lead" initial={init ?? { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={at(T.lead)}>
              Add your hospital bill, the settlement letter and your policy, and BimaAudit checks every deduction against the clause it relies on, line by line.
            </motion.p>
            <motion.div className="ln-actions hs-actions" initial={init ?? { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={at(T.cta)}>
              <MLink to="/" className="btn btn-primary btn-lg ln-btn-lg" whileHover={{ y: -1 }} whileTap={{ scale: 0.98 }}>
                Check my claim
              </MLink>
              <motion.a href="#demo" className="btn btn-outline btn-lg ln-btn-lg hs-demo" whileHover={{ y: -1 }} whileTap={{ scale: 0.98 }}>
                <Icon name="play" size={13} fill="fill" />
                Watch the demo
              </motion.a>
            </motion.div>

            <motion.div className="hs-add" initial={init ?? { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={at(T.strip)}>
              <span className="hs-add-k">What you add</span>
              <ul>
                {DOCS.map(([name, tags]) => (
                  <li key={name}>
                    <Icon name="doc" size={15} />
                    <span>{name}</span>
                    {tags.map((t) => (
                      <span className="hs-tag mono" key={t}>
                        {t}
                      </span>
                    ))}
                  </li>
                ))}
              </ul>
            </motion.div>

            <motion.ul className="hs-trust" initial={init ?? { opacity: 0 }} animate={{ opacity: 1 }} transition={at(T.strip + 0.12)}>
              {TRUST.map((t) => (
                <li key={t}>
                  <Icon name="check" size={14} width={2.6} />
                  {t}
                </li>
              ))}
            </motion.ul>
          </div>

          <figure className="hs-scene" ref={scene} aria-labelledby="hs-cap">
            <motion.div className="hs-letter-wrap" initial={init ?? { opacity: 0, x: -28, rotate: -3.5 }} animate={{ opacity: 1, x: 0, rotate: -2 }} transition={at(T.letter, { duration: 0.8 })}>
              <Letter />
            </motion.div>

            <motion.div className="hs-card" initial={init ?? { clipPath: "inset(0% 0% 100% 0% round 16px)" }} animate={{ clipPath: "inset(0% 0% 0% 0% round 16px)" }} transition={at(T.card, { duration: 0.75 })}>
              <div className="hs-card-head">
                <div>
                  <b>Audit of the settlement</b>
                  <span>
                    {CLAIM.policy}, {CLAIM.days} days
                  </span>
                </div>
                <span className="pill pill-neutral">{SAMPLE_LABEL}</span>
              </div>
              <div className="hs-rows" role="table" aria-label="The most telling lines of the sample audit">
                <div className="hs-row hs-th" role="row">
                  <span role="columnheader">Line</span>
                  <span role="columnheader">Billed</span>
                  <span role="columnheader">Paid</span>
                  <span role="columnheader">Check</span>
                </div>
                {ROWS.map((r, i) => (
                  <motion.div
                    key={r.id}
                    role="row"
                    ref={r.bad ? flagRow : undefined}
                    tabIndex={r.bad ? 0 : undefined}
                    aria-describedby={r.bad ? "hs-clause" : undefined}
                    onMouseEnter={r.bad ? replay : undefined}
                    onFocus={r.bad ? replay : undefined}
                    className={`hs-row${r.bad ? " bad" : " ok"}`}
                    initial={r.bad ? (init ?? { backgroundColor: "rgba(0,0,0,0)" }) : false}
                    animate={r.bad ? { backgroundColor: flagBg } : undefined}
                    transition={{ duration: 0.45, delay: reduce ? 0 : T.flag }}
                  >
                    <span role="cell" className="hs-name">
                      {r.name}
                    </span>
                    <span role="cell" className="mono">
                      {r.billed == null ? "" : inr(r.billed)}
                    </span>
                    <span role="cell" className="mono hs-paid">
                      {inr(r.paid)}
                      {r.note ? <small> {r.note}</small> : null}
                    </span>
                    <span role="cell">
                      <motion.span className={`hs-v${r.bad ? " bad" : ""}`} initial={init ?? { opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={at(r.bad ? T.flag : tickAt(i), { duration: 0.35 })}>
                        <Icon name={r.bad ? "warn" : "check"} size={13} width={r.bad ? 2.2 : 2.6} />
                        {r.tag}
                      </motion.span>
                    </span>
                  </motion.div>
                ))}
                <div className="hs-more" role="row">
                  <span role="cell" className="hs-more-d">+2 more lines, paid in full</span>
                  <span role="cell" className="hs-more-m">Room rent, nursing, surgeon, OT and co-pay: checked, no issue</span>
                </div>
                {reduce ? null : (
                  <motion.span
                    className="hs-scan"
                    aria-hidden="true"
                    initial={{ top: "12%", opacity: 0 }}
                    animate={{ top: "88%", opacity: [0, 1, 1, 0] }}
                    transition={{ top: { delay: T.scan, duration: T.scanDur, ease: "easeInOut" }, opacity: { delay: T.scan, duration: T.scanDur, times: [0, 0.1, 0.85, 1] } }}
                  />
                )}
              </div>
            </motion.div>

            {path ? (
              <svg className="hs-link" aria-hidden="true">
                <motion.circle cx={path.x0} cy={path.y0} r="3.5" initial={init ?? { opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: reduce ? 0 : T.line, duration: 0.2 }} />
                <motion.path key={hot} d={path.d} initial={reduce ? false : { pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: hot ? 0 : T.line, duration: 0.4, ease: EASE }} />
              </svg>
            ) : null}

            <div className="hs-bottom">
              <motion.div className="hs-owed" initial={init ?? { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={at(T.owed, { duration: 0.5 })}>
                <span>You may be owed</span>
                <b className="mono">{inr(MONEY.owed)}</b>
                <small>
                  Paid {inr(MONEY.paid)}. Policy allows {inr(MONEY.allows)} after 10% co-pay.
                </small>
              </motion.div>

              <motion.div id="hs-clause" ref={clause} className="hs-clause" initial={init ?? { opacity: 0 }} animate={{ opacity: 1 }} transition={at(T.clause, { duration: 0.4 })}>
                <span className="hs-clause-k">
                  Policy clause <span className="mono">§4.3</span>
                </span>
                <p>
                  …associated medical expenses are paid in the same proportion{" "}
                  <motion.mark key={hot} initial={reduce ? false : { backgroundSize: "0% 100%" }} animate={{ backgroundSize: "100% 100%" }} transition={{ delay: hlDelay, duration: 0.45, ease: EASE }}>
                    (not applied to pharmacy
                  </motion.mark>
                  , consumables, implants, diagnostics)
                </p>
                <span className="hs-clause-r">IRDAI's June 2020 circular says the same.</span>
              </motion.div>
            </div>

            <figcaption id="hs-cap">{SAMPLE_LABEL}. Figures from the rules engine. A possible discrepancy, not a ruling.</figcaption>
          </figure>
        </div>
      </div>
    </section>
  );
}
