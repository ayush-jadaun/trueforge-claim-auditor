import { useRef } from "react";
import { Link } from "react-router-dom";
import { LADDER } from "./data.js";
import { gsap, useGsap } from "./anim.js";

/** Escalation ladder. A line draws along the steps as the section scrolls through (GSAP scrub); horizontal on wide
 * screens, vertical on narrow ones. Static, it is an ordered list with the line fully drawn. */
export default function Ladder() {
  const ref = useRef(null);

  useGsap(
    ref,
    (ctx) => {
      const wide = ctx.conditions.wide;
      const q = gsap.utils.selector(ref.current);
      const st = { trigger: q(".ld-list")[0], start: wide ? "top 75%" : "top 70%", end: wide ? "top 30%" : "bottom 60%", scrub: 0.5 };
      const tl = gsap.timeline({ scrollTrigger: st, defaults: { ease: "none" } });
      tl.fromTo(q(".ld-line i"), wide ? { scaleX: 0 } : { scaleY: 0 }, wide ? { scaleX: 1, duration: 1 } : { scaleY: 1, duration: 1 }, 0);
      q(".ld-step").forEach((el, i, all) => {
        tl.fromTo(el, { opacity: 0.35 }, { opacity: 1, duration: 0.12 }, (i / Math.max(1, all.length - 1)) * 0.9);
        tl.fromTo(el.querySelector(".ld-dot"), { scale: 0.6 }, { scale: 1, duration: 0.12 }, (i / Math.max(1, all.length - 1)) * 0.9);
      });
      return undefined;
    },
    { wide: "(min-width: 900px)" }
  );

  return (
    <section className="ln-sec ld" aria-labelledby="h-ladder" ref={ref}>
      <div className="ln-in">
        <div className="ln-head">
          <h2 id="h-ladder" className="ln-h2">
            If the insurer says no, or says nothing
          </h2>
          <p className="ln-lead">After a grievance, BimaAudit keeps track of the deadlines and tells you which route is open and from when. Each step cites the rule it comes from, and every filing still waits for your approval.</p>
        </div>
        <div className="ld-wrap">
          <span className="ld-line" aria-hidden="true">
            <i />
          </span>
          <ol className="ld-list">
            {LADDER.map((s) => (
              <li className="ld-step" key={s.title}>
                <span className="ld-dot" aria-hidden="true" />
                <span className="ld-when mono">{s.when}</span>
                <h3>{s.title}</h3>
                <p>{s.text}</p>
                <span className="ld-rule">{s.rule}</span>
              </li>
            ))}
          </ol>
        </div>
        <p className="ld-foot">
          A daily watcher checks open grievances and drafts the next complaint when one is due. See it on the <Link to="/escalations">Escalations</Link> page.
        </p>
      </div>
    </section>
  );
}
