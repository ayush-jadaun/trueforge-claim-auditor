import { useRef } from "react";
import { Icon } from "../components/Icons.jsx";
import { inr } from "../lib/format.js";
import { CLAIM, CLAUSES, LINES, MONEY, RULE, SAMPLE_LABEL } from "./data.js";
import { gsap, useGsap } from "./anim.js";

const STEPS = [
  ["Your documents come in", "The itemised hospital bill (a CSV, or a PDF with selectable text), the insurer's settlement letter (PDF or CSV) and your policy wording: one of the built-in sample policies, or your own PDF."],
  ["The policy's rules are found", "Each limit, ratio and exclusion is tied to the clause it comes from. Rules taken from an imported PDF are quoted word for word, and you approve them first."],
  ["The claim's figures are set out", "Sum insured, days in hospital, what the room cost per day, and the totals on the bill and the letter."],
  ["Every line is compared", "The rules engine works out what the policy allows for each bill line and puts it beside what the insurer paid. AI doesn't calculate any of it."],
  ["Differences are flagged", "Here the insurer halved the pharmacy line using the room-rent ratio. That's ₹7,500 more than the policy allows: a possible discrepancy."],
  ["Each finding shows its evidence", "The clause, the regulator rule, the bill row and the letter row, and what it means after co-pay: ₹6,750 you may be owed."],
];

const FIGS = [
  ["Sum insured", inr(CLAIM.sumInsured)],
  ["Room limit (1%)", `${inr(CLAIM.roomLimit)}/day`],
  ["Room charged", `${inr(CLAIM.roomCharged)}/day`],
  ["Days", String(CLAIM.days)],
];

/**
 * How it works. On large screens (and only with motion allowed) GSAP pins this block and scrubs one timeline through
 * the six steps: each layer of the stage builds on the last. Everywhere else the same markup is a plain, complete
 * page: steps as a list, the stage in its finished state.
 */
export default function Walkthrough() {
  const ref = useRef(null);

  useGsap(
    ref,
    (ctx) => {
      if (!ctx.conditions.pin) return undefined;
      const root = ref.current;
      const q = gsap.utils.selector(root);
      const steps = q(".wk-step > div");
      const nums = q(".wk-n");
      const bad = q(".wk-row.bad")[0];
      const badBg = getComputedStyle(bad).backgroundColor;

      gsap.set(steps, { opacity: 0.32 });
      gsap.set(steps[0], { opacity: 1 });
      gsap.set(q("[data-l]:not([data-l='docs'])"), { autoAlpha: 0, y: 22 });
      const rootCss = getComputedStyle(document.documentElement);
      const on = { color: getComputedStyle(nums[0]).color, borderColor: getComputedStyle(nums[0]).borderTopColor };
      const off = { color: rootCss.getPropertyValue("--muted-2").trim(), borderColor: rootCss.getPropertyValue("--line-3").trim() };
      gsap.set(nums.slice(1), off);
      gsap.set(q(".wk-hl"), { backgroundSize: "0% 100%" });
      gsap.set(q(".wk-fig"), { autoAlpha: 0, y: 10 });
      gsap.set(q(".wk-row"), { autoAlpha: 0, x: 14 });
      gsap.set(bad, { backgroundColor: "rgba(0,0,0,0)" });
      gsap.set(q(".wk-flag"), { autoAlpha: 0, scale: 0.9 });

      const tl = gsap.timeline({
        defaults: { ease: "power2.out", duration: 1 },
        scrollTrigger: { trigger: q(".wk-pin")[0], start: "top top+=72", end: () => `+=${Math.round(window.innerHeight * 3.4)}`, pin: true, scrub: 0.6, anticipatePin: 1, invalidateOnRefresh: true },
      });
      const step = (i, at) => {
        tl.to(steps, { opacity: 0.32, duration: 0.3 }, at).to(steps[i], { opacity: 1, duration: 0.3 }, at);
        tl.to(nums[i], { ...on, duration: 0.3 }, at);
      };

      // step 1 (the documents) is already on screen when the pin starts; hold it briefly
      tl.addLabel("docs", 0).fromTo(q(".wk-doc"), { y: 0 }, { y: -3, stagger: 0.2, duration: 0.4, ease: "sine.inOut", yoyo: true, repeat: 1 }, 0.1).addLabel("policy", 1.2);
      step(1, "policy");
      tl.to(q('[data-l="clause"]'), { autoAlpha: 1, y: 0 }, "policy").to(q(".wk-hl"), { backgroundSize: "100% 100%", stagger: 0.3, ease: "none" }, "policy+=0.5").addLabel("figs", 2.8);
      step(2, "figs");
      tl.to(q('[data-l="figs"]'), { autoAlpha: 1, y: 0, duration: 0.5 }, "figs").to(q(".wk-fig"), { autoAlpha: 1, y: 0, stagger: 0.15 }, "figs+=0.1").addLabel("table", 4.4);
      step(3, "table");
      tl.to(q('[data-l="table"]'), { autoAlpha: 1, y: 0, duration: 0.5 }, "table").to(q(".wk-row"), { autoAlpha: 1, x: 0, stagger: 0.14 }, "table+=0.15").addLabel("flag", 6.2);
      step(4, "flag");
      tl.to(bad, { backgroundColor: badBg, duration: 0.6 }, "flag").to(q(".wk-flag"), { autoAlpha: 1, scale: 1, duration: 0.5 }, "flag+=0.3").addLabel("evi", 7.6);
      step(5, "evi");
      tl.to(q('[data-l="evi"]'), { autoAlpha: 1, y: 0 }, "evi").to({}, { duration: 0.8 });
      tl.fromTo(q(".wk-fill"), { scaleY: 0 }, { scaleY: 1, ease: "none", duration: tl.duration() }, 0);
      return undefined;
    },
    { pin: "(min-width: 1080px) and (min-height: 720px)" }
  );

  return (
    <section id="how" className="ln-sec wk" aria-labelledby="h-how" ref={ref}>
      <div className="ln-in">
        <div className="ln-head">
          <h2 id="h-how" className="ln-h2">
            How an audit works
          </h2>
          <p className="ln-lead">AI reads your documents and explains the result. The amounts come from a fixed rules engine, so the same claim always gives the same answer. Here is the sample claim going through it.</p>
        </div>

        <div className="wk-pin">
          <div className="wk-left">
            <span className="wk-rail" aria-hidden="true">
              <span className="wk-fill" />
            </span>
            <ol className="wk-steps">
              {STEPS.map(([t, p], i) => (
                <li className="wk-step" key={t}>
                  <span className="wk-n mono" aria-hidden="true">
                    {i + 1}
                  </span>
                  <div>
                    <h3>{t}</h3>
                    <p>{p}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>

          <div className="wk-stage" aria-label={`The sample claim at each step (${SAMPLE_LABEL})`} role="group">
            <div className="wk-docs" data-l="docs">
              {CLAIM.files.map((f) => (
                <div className="wk-doc" key={f.name}>
                  <Icon name="doc" size={18} />
                  <div>
                    <b>{f.kind}</b>
                    <span>
                      <span className="mono">{f.name}</span>, {f.sub}
                    </span>
                  </div>
                </div>
              ))}
            </div>

            <div className="wk-clause" data-l="clause">
              <p>
                <span className="mono wk-cid">{CLAUSES.room.id}</span>
                <span>
                  Room rent limited to <mark className="wk-hl">1% of Sum Insured per day</mark>
                </span>
              </p>
              <p>
                <span className="mono wk-cid">{CLAUSES.prop.id}</span>
                <span>
                  {CLAUSES.prop.lead}
                  <mark className="wk-hl">{CLAUSES.prop.key})</mark>
                </span>
              </p>
            </div>

            <dl className="wk-figs" data-l="figs">
              {FIGS.map(([k, v]) => (
                <div className="wk-fig" key={k}>
                  <dt>{k}</dt>
                  <dd className="money">{v}</dd>
                </div>
              ))}
            </dl>

            <div className="wk-table" data-l="table">
              <div className="wk-row wk-th" aria-hidden="true">
                <span>Bill line</span>
                <span>Billed</span>
                <span>Policy allows</span>
                <span>Insurer paid</span>
              </div>
              {LINES.map((l) => (
                <div className={`wk-row${l.verdict === "over" ? " bad" : ""}`} key={l.row}>
                  <span>
                    {l.name}
                    {l.verdict === "over" ? <span className="wk-flag pill pill-cut">{inr(l.ours - l.paid)} over</span> : null}
                  </span>
                  <span className="money">{inr(l.billed)}</span>
                  <span className="money">{inr(l.ours)}</span>
                  <span className="money wk-paid">{inr(l.paid)}</span>
                </div>
              ))}
            </div>

            <div className="wk-evi" data-l="evi">
              <div>
                <b>Possible discrepancy on row 5, Pharmacy</b>
                <p>
                  {RULE.plain} Source: <span className="mono">bill.csv row 5</span>, <span className="mono">settlement.pdf p.1 row 5</span>, Shield Basic {CLAUSES.prop.id}, {RULE.circular}.
                </p>
              </div>
              <div className="wk-owed">
                <span>May be owed, after 10% co-pay</span>
                <b className="money">{inr(MONEY.owed)}</b>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
