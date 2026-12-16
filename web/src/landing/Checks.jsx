import { useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { CHECK_GROUPS } from "./data.js";
import { EASE, gsap, useGsap } from "./anim.js";

const ALL = CHECK_GROUPS.flatMap((g) => g.items.map((it) => ({ ...it, group: g.group })));

function Quote({ text, hl }) {
  const i = text.indexOf(hl);
  if (i < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, i)}
      <mark>{hl}</mark>
      {text.slice(i + hl.length)}
    </>
  );
}

/** What BimaAudit checks: an index of checks beside a page of policy wording. Selecting a check moves a shared marker
 * and swaps the page (Motion). The page itself opens with a clip-path wipe the first time it scrolls in (GSAP). */
export default function Checks() {
  const [sel, setSel] = useState("prop");
  const ref = useRef(null);
  const tabs = useRef({});
  const cur = ALL.find((c) => c.id === sel) || ALL[0];

  useGsap(ref, () => {
    gsap.fromTo(".ck-page", { clipPath: "inset(0% 0% 100% 0% round 16px)" }, { clipPath: "inset(0% 0% 0% 0% round 16px)", duration: 1.1, ease: "power3.inOut", scrollTrigger: { trigger: ".ck-page", start: "top 80%", once: true } });
  });

  const onKey = (e) => {
    const i = ALL.findIndex((c) => c.id === sel);
    const d = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? -1 : 0;
    let n = -1;
    if (d) n = (i + d + ALL.length) % ALL.length;
    if (e.key === "Home") n = 0;
    if (e.key === "End") n = ALL.length - 1;
    if (n < 0) return;
    e.preventDefault();
    setSel(ALL[n].id);
    tabs.current[ALL[n].id]?.focus();
  };

  return (
    <section id="checks" className="ln-sec ln-alt ck" aria-labelledby="h-checks" ref={ref}>
      <div className="ln-in">
        <div className="ln-head">
          <h2 id="h-checks" className="ln-h2">
            What BimaAudit checks
          </h2>
          <p className="ln-lead">The rules insurers most often use to reduce a claim, the deductions themselves, and the settlement letter's own figures. Each check is made against the wording of your policy. Pick one to see the clause it reads.</p>
        </div>

        <div className="ck-grid">
          <div className="ck-index" role="tablist" aria-label="Checks" aria-orientation="vertical" onKeyDown={onKey}>
            {CHECK_GROUPS.map((g) => (
              <div className="ck-group" key={g.group} role="presentation">
                <span className="ck-gname" role="presentation">
                  {g.group}
                </span>
                {g.items.map((it) => (
                  <button
                    key={it.id}
                    ref={(el) => (tabs.current[it.id] = el)}
                    role="tab"
                    id={`ck-tab-${it.id}`}
                    aria-selected={sel === it.id}
                    aria-controls="ck-panel"
                    tabIndex={sel === it.id ? 0 : -1}
                    onClick={() => setSel(it.id)}
                    className="ck-tab"
                  >
                    {sel === it.id ? <motion.span layoutId="ck-mark" className="ck-mark" transition={{ type: "spring", stiffness: 380, damping: 36 }} /> : null}
                    <span className="ck-tab-t">{it.name}</span>
                    <span className="ck-tab-c money">{it.clause}</span>
                  </button>
                ))}
              </div>
            ))}
          </div>

          <div className="ck-page" id="ck-panel" role="tabpanel" aria-labelledby={`ck-tab-${cur.id}`}>
            <div className="ck-page-head">
              <span>{cur.clause === "Letter" ? "Sample settlement letter" : cur.clause === "Schedule" ? "Sample policy schedule" : "Synthetic Shield Basic, policy wording"}</span>
              <span className="money">{cur.clause}</span>
            </div>
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={cur.id} className="ck-body" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.3, ease: EASE }}>
                <span className="ck-group-tag">{cur.group}</span>
                <h3>{cur.name}</h3>
                <blockquote className="ck-quote">
                  <Quote text={cur.quote} hl={cur.hl} />
                </blockquote>
                <div className="ck-plain">
                  <div>
                    <span className="ck-k">In plain words</span>
                    <p>{cur.plain}</p>
                  </div>
                  <div>
                    <span className="ck-k">How the audit uses it</span>
                    <p>{cur.sample}</p>
                  </div>
                </div>
              </motion.div>
            </AnimatePresence>
            <p className="ck-foot">Quoted from Synthetic Shield Basic, a fictional sample policy. Your report quotes your own policy.</p>
          </div>
        </div>
      </div>
    </section>
  );
}
