import { useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, LayoutGroup, motion } from "motion/react";
import { Icon } from "../components/Icons.jsx";
import { inr } from "../lib/format.js";
import { CLAIM, CUTS, LINES, MONEY, SAMPLE_LABEL, SPLIT } from "./data.js";
import { EASE } from "./anim.js";

const TAGS = {
  correct: ["pill-ok", "Follows your policy"],
  too_much: ["pill-cut", "Possible discrepancy"],
  under: ["pill-neutral", "Less than allowed"],
};
const FILTERS = [
  ["all", "All", () => true],
  ["cut", "Reduced", (l) => l.cut],
  ["bad", "Disputed", (l) => l.verdict === "over"],
];

function SplitBar({ title, total, parts, id }) {
  return (
    <div className="rp-split">
      <div className="rp-split-head">
        <span>{title}</span>
        <b className="money">{inr(total)}</b>
      </div>
      <div className="rp-bar" role="img" aria-labelledby={`${id}-l`}>
        {parts.map((p, i) => (
          <motion.span
            key={p.k}
            className={`rp-seg t-${p.tone}`}
            style={{ flexGrow: p.v, transformOrigin: "left center" }}
            initial={{ scaleX: 0 }}
            whileInView={{ scaleX: 1 }}
            viewport={{ once: true, amount: 0.8 }}
            transition={{ duration: 0.7, delay: 0.1 + i * 0.12, ease: EASE }}
          />
        ))}
      </div>
      <ul className="rp-legend" id={`${id}-l`}>
        {parts.map((p) => (
          <li key={p.k}>
            <span className={`rp-key t-${p.tone}`} aria-hidden="true" />
            <span>{p.k}</span>
            <span className="money">{inr(p.v)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Cut({ c, open, onToggle }) {
  const [cls, tag] = TAGS[c.verdict];
  return (
    <li className={`rp-cut${c.verdict === "too_much" ? " bad" : ""}`}>
      <button className="rp-cut-btn" aria-expanded={open} aria-controls={`rp-cut-${c.key}`} onClick={onToggle}>
        <span className="rp-cut-l">
          <b>{c.label}</b>
          <span className={`pill ${cls}`}>{tag}</span>
        </span>
        <span className="money rp-cut-amt">{inr(c.amount)}</span>
        <motion.span className="rp-chev" animate={{ rotate: open ? 45 : 0 }} transition={{ duration: 0.25, ease: EASE }} aria-hidden="true">
          <Icon name="plus" size={16} />
        </motion.span>
      </button>
      <AnimatePresence initial={false}>
        {open ? (
          <motion.div id={`rp-cut-${c.key}`} className="rp-cut-body" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.32, ease: EASE }}>
            <div className="rp-cut-in">
              <p>{c.why}</p>
              <p className="rp-src">
                <span>Evidence</span>
                {c.clause}
                {c.rows.length ? `; bill rows ${c.rows.join(", ")}` : ""}
              </p>
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </li>
  );
}

function Lines() {
  const [filter, setFilter] = useState("all");
  const [sel, setSel] = useState(5);
  const shown = LINES.filter(FILTERS.find((f) => f[0] === filter)[2]);
  const line = LINES.find((l) => l.row === sel) || LINES[4];

  return (
    <div className="rp-lines">
      <div className="rp-lines-head">
        <h3>Line by line</h3>
        <div className="seg rp-seg" role="group" aria-label="Filter bill lines">
          {FILTERS.map(([id, label, fn]) => (
            <button
              key={id}
              aria-pressed={filter === id}
              onClick={() => {
                setFilter(id);
                if (id === "bad") setSel(5);
              }}
            >
              {filter === id ? <motion.span layoutId="rp-seg" className="rp-seg-mark" transition={{ type: "spring", stiffness: 500, damping: 40 }} /> : null}
              <span>
                {label} <span className="money muted">{LINES.filter(fn).length}</span>
              </span>
            </button>
          ))}
        </div>
      </div>
      <div className="rp-lines-grid">
        <div className="rp-table" role="group" aria-label="Bill lines of the sample claim. Select a line to see its evidence.">
          <div className="rp-tr rp-th" aria-hidden="true">
            <span>Bill line</span>
            <span>Billed</span>
            <span>Policy allows</span>
            <span>Insurer paid</span>
          </div>
          <LayoutGroup>
            <AnimatePresence initial={false} mode="popLayout">
              {shown.map((l) => (
                <motion.button
                  layout
                  key={l.row}
                  aria-label={`Row ${l.row}, ${l.name}: billed ${inr(l.billed)}, policy allows ${inr(l.ours)}, insurer paid ${inr(l.paid)}`}
                  className={`rp-tr rp-pick${l.verdict === "over" ? " bad" : ""}${sel === l.row ? " sel" : ""}`}
                  aria-pressed={sel === l.row}
                  onClick={() => setSel(l.row)}
                  initial={{ opacity: 0, y: -6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, transition: { duration: 0.15 } }}
                  transition={{ duration: 0.3, ease: EASE }}
                >
                  <span aria-hidden="true">
                    <span className="money rp-rn">{l.row}</span>
                    {l.name}
                  </span>
                  <span aria-hidden="true" className="money">
                    {inr(l.billed)}
                  </span>
                  <span aria-hidden="true" className="money">
                    {inr(l.ours)}
                  </span>
                  <span aria-hidden="true" className="money rp-paid">
                    {inr(l.paid)}
                  </span>
                </motion.button>
              ))}
            </AnimatePresence>
          </LayoutGroup>
        </div>
        <aside className="rp-evi" aria-live="polite">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={line.row} initial={{ opacity: 0, x: 8 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -8 }} transition={{ duration: 0.25, ease: EASE }}>
              <span className={`pill ${line.verdict === "over" ? "pill-cut" : line.cut ? "pill-ok" : "pill-neutral"}`}>{line.verdict === "over" ? "Possible discrepancy" : line.cut ? "Reduced, follows policy" : "Paid in full"}</span>
              <h4>
                Row {line.row}, {line.name}
              </h4>
              <p>{line.reason.endsWith(".") ? line.reason : `${line.reason}.`}</p>
              <dl>
                <div>
                  <dt>Bill</dt>
                  <dd className="mono">bill.csv row {line.row}</dd>
                </div>
                <div>
                  <dt>Letter</dt>
                  <dd className="mono">settlement.pdf p.1 row {line.row}</dd>
                </div>
                {line.clause ? (
                  <div>
                    <dt>Clause</dt>
                    <dd className="mono">Shield Basic {line.clause}</dd>
                  </div>
                ) : null}
              </dl>
              {line.verdict === "over" ? <p className="rp-evi-bad">{inr(line.ours - line.paid)} more cut than the policy allows on this line.</p> : null}
            </motion.div>
          </AnimatePresence>
        </aside>
      </div>
    </div>
  );
}

function Letter() {
  const [state, setState] = useState("draft");
  const F = ({ children }) => <span className="fig">{children}</span>;
  return (
    <div className="rp-letter">
      <div className="rp-letter-head">
        <div>
          <b>Grievance, drafted from the audit</b>
          <span>Example draft, {SAMPLE_LABEL.toLowerCase()}</span>
        </div>
        <span className="rp-checked">
          <Icon name="check" size={14} width={2.6} /> Figures checked
        </span>
      </div>
      <div className="rp-paper">
        <p>
          <b>Subject:</b> Review of the settlement of my claim, pharmacy deduction
        </p>
        <p>
          Row 5 of my hospital bill (Pharmacy, <F>₹15,000</F>) was paid at <F>₹7,500</F> under clause 4.3, proportionate deduction. Clause 4.3 of my policy says this deduction is not applied to pharmacy, and the IRDAI circular on proportionate deduction norms (June 2020) says the same.
        </p>
        <p>
          After the <F>10%</F> co-payment, I believe <F>₹6,750</F> is still due. Please review the deduction and reply within 14 days.
        </p>
      </div>
      <div className="rp-letter-foot">
        <AnimatePresence mode="wait" initial={false}>
          {state === "draft" ? (
            <motion.div key="d" className="rp-letter-act" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}>
              <motion.button className="btn btn-primary btn-sm" whileTap={{ scale: 0.97 }} onClick={() => setState("sent")}>
                Approve &amp; send
              </motion.button>
              <span>Nothing goes out until you press this. You can edit or discard the draft instead.</span>
            </motion.div>
          ) : (
            <motion.div key="s" className="rp-letter-act ok" initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.25, ease: EASE }}>
              <Icon name="check" size={16} width={2.6} />
              <span>Approved. In this demo, approved letters go to a mock outbox, not a real insurer.</span>
              <button className="btn btn-ghost btn-sm" onClick={() => setState("draft")}>
                Reset
              </button>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

/** Sample audit results: what someone actually receives. Motion only: bars grow once when seen, cuts expand, the line
 * table filters with shared-layout transitions, the evidence panel swaps with the selection. */
export default function Report() {
  const [open, setOpen] = useState("pharmacy");
  return (
    <section id="report" className="ln-sec ln-alt rp" aria-labelledby="h-report">
      <div className="ln-in">
        <div className="ln-head">
          <h2 id="h-report" className="ln-h2">
            What you get back
          </h2>
          <p className="ln-lead">A report that sets what you were billed, what your policy allows and what the insurer paid side by side, with every cut explained and sourced. This is the real output for the sample claim. Try it.</p>
        </div>

        <article className="rp-card" aria-label={`Audit report, ${SAMPLE_LABEL}`}>
          <header className="rp-card-head">
            <div>
              <span className="rp-meta">
                {CLAIM.policy}, sum insured {inr(CLAIM.sumInsured)}, {CLAIM.days} days in hospital
              </span>
              <h3 className="rp-verdict">
                The insurer may have underpaid you by <span className="money">{inr(MONEY.owed)}</span>
              </h3>
              <p>Three of the insurer's four cuts follow your policy. One may not: medicines were halved, and the policy says they shouldn't be reduced for room rent.</p>
            </div>
            <span className="pill pill-neutral">{SAMPLE_LABEL}</span>
          </header>

          <div className="rp-splits">
            <SplitBar id="rp-ins" title="What the insurer did with the ₹78,000 bill" total={MONEY.paid} parts={SPLIT.insurer} />
            <SplitBar id="rp-pol" title="What your policy allows on the same bill" total={MONEY.allows} parts={SPLIT.policy} />
            <p className="rp-note">Both bars are the same ₹78,000 bill on one scale. The gap between what was paid and what's allowed, {inr(MONEY.owed)}, is the {inr(MONEY.overDeducted)} pharmacy cut minus ₹750: the insurer took ₹4,150 in co-pay where the policy allows ₹4,900.</p>
          </div>

          <div className="rp-body">
            <div className="rp-cuts">
              <h3>The insurer's cuts</h3>
              <ul>
                {CUTS.map((c) => (
                  <Cut key={c.key} c={c} open={open === c.key} onToggle={() => setOpen(open === c.key ? "" : c.key)} />
                ))}
              </ul>
            </div>
            <Lines />
          </div>
        </article>

        <div className="rp-next">
          <div className="rp-next-copy">
            <h3>What you can do with it</h3>
            <p>If there's a possible discrepancy, BimaAudit drafts a grievance using only figures from the audit. A check refuses any draft with a number that isn't in the audit, or with promises. You read it, then approve, edit or discard it.</p>
            <p>If documents are missing, it drafts a request to the hospital instead. If nothing is wrong, the report says so.</p>
            <Link to="/claims/sample-settlement-pdf" className="btn btn-outline btn-md">
              Open the sample claim in the app
            </Link>
          </div>
          <Letter />
        </div>
      </div>
    </section>
  );
}
