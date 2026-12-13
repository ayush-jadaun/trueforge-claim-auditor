// Animation plumbing for the landing page only (this module is reached only from the lazy /welcome chunk).
// GSAP owns scroll-linked work (pinning, scrubbing, clip-path reveals); Motion owns interaction and entrance.
// One system per element. Everything renders in its final, readable state first; GSAP only animates FROM a hidden
// state inside a matchMedia that requires prefers-reduced-motion: no-preference.
import { useLayoutEffect } from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

gsap.registerPlugin(ScrollTrigger);

export { gsap, ScrollTrigger };

export const EASE = [0.22, 1, 0.36, 1]; // Motion: quick out, long settle, no overshoot
export const MOTION_OK = "(prefers-reduced-motion: no-preference)";

/**
 * Run GSAP setup inside a matchMedia scoped to `ref`. `setup(ctx)` receives {conditions} for the queries in `queries`
 * (MOTION_OK is always required). Everything is reverted on unmount, so React keeps owning the DOM.
 */
export function useGsap(ref, setup, queries = {}, deps = []) {
  useLayoutEffect(() => {
    if (!ref.current) return undefined;
    const mm = gsap.matchMedia(ref.current);
    mm.add({ ok: MOTION_OK, ...queries }, (ctx) => {
      if (!ctx.conditions.ok) return undefined;
      return setup(ctx);
    });
    return () => mm.revert();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}
