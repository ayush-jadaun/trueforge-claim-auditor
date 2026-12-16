import { useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { inr } from "../lib/format.js";
import { CODES, MONEY, SAMPLE_LABEL } from "./data.js";
import { EASE, gsap, useGsap } from "./anim.js";

/** The problem: a deduction sheet in the insurer's words, translated on demand (Motion). The sheet drifts against the
 * copy as the section passes (GSAP, scrubbed, small range). */
export default function Problem() {
  const [plain, setPlain] = useState(false);
  const ref = useRef(null);

  useGsap(ref, () => {
    gsap.fromTo(".pb-drift", { y: 48 }, { y: -48, ease: "none", scrollTrigger: { trigger: ref.current, start: "top bottom", end: "bottom top", scrub: true } });
  });

  return (
    <section className="ln-sec ln-alt pb" aria-labelledby="h-problem" ref={ref}>
      <div className="ln-in pb-grid">
        <div className="pb-copy">
          <h2 id="h-problem" className="ln-h2">
            A settlement letter tells you what was cut. It rarely tells you why.
          </h2>
          <p className="ln-lead">
            Insurers list deductions as clause numbers and short codes. To know whether a cut is fair, you'd have to find each clause in your policy, read it, and redo the arithmetic for every bill line.
          </p>
          <div className="pb-points">
            <p>
              <b>Some cuts are allowed.</b> If your room cost more than your plan's daily limit, many policies reduce related charges such as nursing and the surgeon's fee in the same ratio.
            </p>
            <p>
              <b>Some are not.</b> The same clauses, and IRDAI's rules, usually say medicines, consumables, implants and tests must not be reduced that way. On a deduction sheet the two look identical.
            </p>
          </div>
        </div>

        <div className="pb-drift">
          <figure className="pb-sheet" aria-labelledby="pb-cap">
            <div className="pb-sheet-head">
              <b>Deductions, as listed on the letter</b>
              <div className="seg pb-seg" role="group" aria-label="How to show the deductions">
                {[
                  [false, "Insurer's words"],
                  [true, "Plain words"],
                ].map(([v, label]) => (
                  <button key={label} aria-pressed={plain === v} onClick={() => setPlain(v)}>
                    {plain === v ? <motion.span layoutId="pb-seg" className="pb-seg-mark" transition={{ type: "spring", stiffness: 500, damping: 40 }} /> : null}
                    <span>{label}</span>
                  </button>
                ))}
              </div>
            </div>
            <ul className="pb-rows">
              {CODES.map((c, i) => (
                <li key={i} className={c.bad && plain ? "bad" : undefined}>
                  <AnimatePresence mode="wait" initial={false}>
                    {plain ? (
                      <motion.div key="p" className="pb-plain" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.28, delay: i * 0.05, ease: EASE }}>
                        <span>{c.plain}</span>
                        <span className={`pill ${c.bad ? "pill-cut" : c.fair === "Less than allowed" ? "pill-neutral" : "pill-ok"}`}>{c.fair}</span>
                      </motion.div>
                    ) : (
                      <motion.div key="c" className="pb-code mono" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.28, delay: i * 0.05, ease: EASE }}>
                        {c.code}
                      </motion.div>
                    )}
                  </AnimatePresence>
                  <span className="money pb-amt">{inr(c.amt)}</span>
                </li>
              ))}
              <li className="pb-total">
                <span>Net payable</span>
                <span className="money">{inr(MONEY.paid)}</span>
              </li>
            </ul>
            <figcaption id="pb-cap">{SAMPLE_LABEL}. The codes are the clause references from the sample letter; the plain readings come from BimaAudit's audit of it.</figcaption>
          </figure>
        </div>
      </div>
    </section>
  );
}
