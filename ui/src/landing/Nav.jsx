import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion, useMotionValueEvent, useScroll } from "motion/react";
import { LogoMark, Icon } from "../components/Icons.jsx";
import { EASE } from "./anim.js";

export const NAV = [
  ["how", "How it works"],
  ["checks", "What it checks"],
  ["demo", "Demo"],
  ["report", "Sample report"],
  ["faq", "Questions"],
];

const MLink = motion.create(Link);

/** Sticky nav (Motion): hides while reading downwards, returns on any upward scroll; active-section marker is a shared
 * layout element; the mobile menu animates its height. */
export default function Nav() {
  const { scrollY } = useScroll();
  const [hidden, setHidden] = useState(false);
  const [raised, setRaised] = useState(false);
  const [menu, setMenu] = useState(false);
  const [active, setActive] = useState("");

  useMotionValueEvent(scrollY, "change", (y) => {
    const prev = scrollY.getPrevious() ?? 0;
    setRaised(y > 8);
    if (menu) return;
    if (y > prev + 4 && y > 520) setHidden(true);
    else if (y < prev - 4 || y < 520) setHidden(false);
  });

  useEffect(() => {
    const els = NAV.map(([id]) => document.getElementById(id)).filter(Boolean);
    const seen = new Map();
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) seen.set(e.target.id, e.isIntersecting);
        const first = NAV.find(([id]) => seen.get(id));
        setActive(first ? first[0] : "");
      },
      { rootMargin: "-45% 0px -50% 0px" }
    );
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!menu) return undefined;
    const onKey = (e) => e.key === "Escape" && setMenu(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menu]);

  return (
    <motion.header
      className={`ln-nav${raised || menu ? " on" : ""}`}
      initial={{ opacity: 0, y: -12 }}
      animate={{ opacity: 1, y: hidden ? "-100%" : 0 }}
      transition={{ duration: hidden ? 0.28 : 0.45, ease: EASE }}
      onFocusCapture={() => setHidden(false)}
    >
      <div className="ln-in ln-nav-in">
        <a href="#top" className="ln-brand" aria-label="BimaAudit, back to top">
          <LogoMark size={26} />
          <span>BimaAudit</span>
        </a>
        <nav aria-label="Sections" className="ln-links">
          {NAV.map(([id, label]) => (
            <a key={id} href={`#${id}`} aria-current={active === id ? "location" : undefined}>
              {active === id ? <motion.span layoutId="ln-nav-mark" className="ln-nav-mark" transition={{ type: "spring", stiffness: 420, damping: 38 }} /> : null}
              <span className="ln-nav-t">{label}</span>
            </a>
          ))}
        </nav>
        <div className="ln-nav-cta">
          <Link to="/claims" className="ln-signin">
            Open the app
          </Link>
          <MLink to="/" className="btn btn-primary btn-md ln-btn" whileTap={{ scale: 0.97 }}>
            Check my claim
          </MLink>
          <button className="ln-burger" onClick={() => setMenu((m) => !m)} aria-expanded={menu} aria-controls="ln-mmenu" aria-label={menu ? "Close menu" : "Open menu"}>
            <Icon name={menu ? "x" : "list"} size={20} />
          </button>
        </div>
      </div>
      <AnimatePresence initial={false}>
        {menu ? (
          <motion.nav
            id="ln-mmenu"
            aria-label="Sections, mobile"
            className="ln-mmenu"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.32, ease: EASE }}
          >
            <div className="ln-mmenu-in">
              {NAV.map(([id, label], i) => (
                <motion.a key={id} href={`#${id}`} onClick={() => setMenu(false)} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.04 * i + 0.05, duration: 0.3, ease: EASE }}>
                  {label}
                </motion.a>
              ))}
              <div className="ln-mmenu-cta">
                <Link to="/" className="btn btn-primary btn-lg">
                  Check my claim
                </Link>
                <Link to="/claims" className="btn btn-outline btn-lg">
                  Open the app
                </Link>
              </div>
            </div>
          </motion.nav>
        ) : null}
      </AnimatePresence>
    </motion.header>
  );
}
