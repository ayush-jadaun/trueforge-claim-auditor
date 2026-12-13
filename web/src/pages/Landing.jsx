import { useEffect } from "react";
import { MotionConfig } from "motion/react";
import { useDocumentTitle } from "../lib/hooks.js";
import { ScrollTrigger } from "../landing/anim.js";
import Nav from "../landing/Nav.jsx";
import Hero from "../landing/Hero.jsx";
import Problem from "../landing/Problem.jsx";
import Walkthrough from "../landing/Walkthrough.jsx";
import Checks from "../landing/Checks.jsx";
import DemoVideo from "../landing/DemoVideo.jsx";
import Report from "../landing/Report.jsx";
import Ladder from "../landing/Ladder.jsx";
import { Faq, FinalCta, Footer, Trust } from "../landing/Closing.jsx";
import "../landing/landing.css";

// Marketing page at /welcome. Lazy-loaded from App.jsx, so motion, gsap and this CSS stay out of the app's other
// screens. Every figure shown is the rules engine's output for the synthetic sample claim (see landing/data.js).
export default function Landing() {
  useDocumentTitle("BimaAudit · check your health insurance claim settlement");

  useEffect(() => {
    document.documentElement.classList.add("ln-root");
    // pinned and scrubbed sections measure the page; measure again once web fonts have settled the layout
    let alive = true;
    document.fonts?.ready.then(() => alive && ScrollTrigger.refresh());
    return () => {
      alive = false;
      document.documentElement.classList.remove("ln-root");
    };
  }, []);

  return (
    <MotionConfig reducedMotion="user">
      <div className="ln" id="top">
        <a className="ln-skip" href="#main">
          Skip to content
        </a>
        <Nav />
        <main id="main">
          <Hero />
          <Problem />
          <Walkthrough />
          <Checks />
          <DemoVideo />
          <Report />
          <Ladder />
          <Trust />
          <Faq />
          <FinalCta />
        </main>
        <Footer />
      </div>
    </MotionConfig>
  );
}
