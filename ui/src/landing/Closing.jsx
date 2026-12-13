import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import { Icon, LogoMark } from "../components/Icons.jsx";
import { FAQ } from "./data.js";
import { EASE, gsap, useGsap } from "./anim.js";

const WHO = [
  ["Reading your documents and writing the explanations", "AI model", "The model reads the bill, the letter and the policy, and puts the findings into plain words."],
  ["Every rupee figure", "Rules engine", "Fixed rules, no estimates. The same claim always gives the same numbers, and each cites its bill row and clause."],
  ["Bill line categories", "Published list, then you", "Lines are matched from a keyword list. If one can't be matched, you pick the category and the report marks it as your choice."],
  ["Rules from your own policy PDF", "AI, code, then you", "The model drafts the rules; code checks each rule's quote appears word for word in the PDF; you approve them before use."],
  ["Grievance and document letters", "AI, code, then you", "The model drafts; code rejects any figure or percentage not in the audit, and any promise. You approve, edit or discard."],
  ["Sending anything to anyone", "Only you", "Nothing goes out without your approval. In this demo, approved letters land in a mock outbox."],
];

const LIMITS = [
  "It isn't legal advice. A possible discrepancy is a reading of your policy; the insurer makes the decision.",
  "Bills must be a CSV file or a PDF with selectable text. Photos and scans aren't supported yet.",
  "The built-in policies are synthetic samples for testing. For your own cover, import your policy wording.",
  "It checks the rules listed on this page. Anything outside them is left for you or an adviser to judge.",
];

/** Trust and transparency. Rows of the "who does what" ledger unmask in sequence when the table scrolls in (GSAP,
 * once). */
export function Trust() {
  const ref = useRef(null);
  useGsap(ref, () => {
    const q = gsap.utils.selector(ref.current);
    gsap.fromTo(q(".tr-row"), { clipPath: "inset(0% 100% 0% 0%)" }, { clipPath: "inset(0% 0% 0% 0%)", duration: 0.8, ease: "power3.out", stagger: 0.09, scrollTrigger: { trigger: q(".tr-ledger")[0], start: "top 78%", once: true } });
  });

  return (
    <section id="trust" className="ln-sec ln-alt tr" aria-labelledby="h-trust" ref={ref}>
      <div className="ln-in">
        <div className="ln-head">
          <h2 id="h-trust" className="ln-h2">
            What's automated, and what stays with you
          </h2>
          <p className="ln-lead">AI is useful for reading documents and explaining them. It isn't trusted with the money, and it can't act on its own. Here's exactly who does what.</p>
        </div>
        <div className="tr-ledger" role="table" aria-label="Who does each part of an audit">
          <div className="tr-row tr-th" role="row">
            <span role="columnheader">Task</span>
            <span role="columnheader">Done by</span>
            <span role="columnheader">How</span>
          </div>
          {WHO.map(([task, who, how]) => (
            <div className="tr-row" role="row" key={task}>
              <span role="rowheader" className="tr-task">
                {task}
              </span>
              <span role="cell" className="tr-who">
                {who}
              </span>
              <span role="cell" className="tr-how">
                {how}
              </span>
            </div>
          ))}
        </div>
        <div className="tr-two">
          <div>
            <h3>Your documents</h3>
            <p>Each claim's files are kept in that claim's folder on the computer running BimaAudit. To read them and explain the result, their text is sent to the AI model BimaAudit is set up to use. Letters and complaints are saved as drafts until you approve them.</p>
          </div>
          <div>
            <h3>Limits worth knowing</h3>
            <ul className="tr-limits">
              {LIMITS.map((l) => (
                <li key={l}>{l}</li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </section>
  );
}

function FaqItem({ q, a, open, onToggle, i }) {
  return (
    <div className="fq-item">
      <h3>
        <button aria-expanded={open} aria-controls={`fq-${i}`} id={`fq-b-${i}`} onClick={onToggle}>
          <span>{q}</span>
          <motion.span className="fq-ic" animate={{ rotate: open ? 45 : 0 }} transition={{ duration: 0.25, ease: EASE }} aria-hidden="true">
            <Icon name="plus" size={18} />
          </motion.span>
        </button>
      </h3>
      <AnimatePresence initial={false}>
        {open ? (
          <motion.div id={`fq-${i}`} role="region" aria-labelledby={`fq-b-${i}`} className="fq-a" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.34, ease: EASE }}>
            <p>{a}</p>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}

export function Faq() {
  const [open, setOpen] = useState(0);
  return (
    <section id="faq" className="ln-sec fq" aria-labelledby="h-faq">
      <div className="ln-in fq-grid">
        <div className="fq-side">
          <h2 id="h-faq" className="ln-h2">
            Questions
          </h2>
          <p className="ln-lead">The things people usually ask before trusting a tool with their claim.</p>
        </div>
        <div className="fq-list">
          {FAQ.map(([q, a], i) => (
            <FaqItem key={q} q={q} a={a} i={i} open={open === i} onToggle={() => setOpen(open === i ? -1 : i)} />
          ))}
        </div>
      </div>
    </section>
  );
}

const MLink = motion.create(Link);

/** Final call to action: the band opens from an inset as it scrolls in (GSAP scrub). */
export function FinalCta() {
  const ref = useRef(null);
  useGsap(ref, () => {
    gsap.fromTo(".fc-band", { clipPath: "inset(0% 4% 0% 4% round 28px)" }, { clipPath: "inset(0% 0% 0% 0% round 0px)", ease: "none", scrollTrigger: { trigger: ref.current, start: "top bottom", end: "top 35%", scrub: 0.5 } });
  });
  return (
    <section className="fc" aria-labelledby="h-cta" ref={ref}>
      <div className="fc-band">
        <div className="ln-in fc-grid">
          <div>
            <h2 id="h-cta" className="ln-h2">
              Have a settlement letter that doesn't add up?
            </h2>
            <p className="fc-lead">Bring the bill, the letter and your policy. You'll see which cuts follow your policy, which may not, and the clause behind each, before you decide what to do.</p>
          </div>
          <div className="fc-actions">
            <MLink to="/" className="btn btn-lg fc-btn" whileHover={{ y: -1 }} whileTap={{ scale: 0.98 }}>
              Check my claim
            </MLink>
            <MLink to="/claims/sample-settlement-pdf" className="btn btn-lg fc-ghost" whileHover={{ y: -1 }} whileTap={{ scale: 0.98 }}>
              Open the sample claim
            </MLink>
          </div>
        </div>
      </div>
    </section>
  );
}

export function Footer() {
  return (
    <footer className="ln-foot">
      <div className="ln-in ln-foot-in">
        <div className="ln-foot-brand">
          <LogoMark size={22} />
          <b>BimaAudit</b>
        </div>
        <p>BimaAudit compares a health-insurance settlement with the policy wording. It is not legal advice. Sample data on this page is synthetic; the policy and insurer named in it are fictional.</p>
        <nav aria-label="App" className="ln-foot-links">
          <Link to="/">Assistant</Link>
          <Link to="/claims">Claims</Link>
          <Link to="/escalations">Escalations</Link>
          <a href="#top">Back to top</a>
        </nav>
      </div>
    </footer>
  );
}
