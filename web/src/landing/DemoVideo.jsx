import { useCallback, useEffect, useRef, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { Icon, LogoMark } from "../components/Icons.jsx";
import { gsap, useGsap } from "./anim.js";

const MEDIA = {
  mp4: "/media/bimaaudit-demo.mp4",
  webm: "/media/bimaaudit-demo.webm",
  poster: "/media/bimaaudit-demo-poster.jpg",
  mobile: "/media/bimaaudit-demo-mobile.mp4",
  meta: "/media/bimaaudit-demo.json",
};

// Fallback chapters, used only until (or if) the video's JSON arrives. Same order as the video's storyboard.
const FALLBACK_CHAPTERS = [
  { t: 0, title: "Documents arrive" },
  { t: 7, title: "The clause is found" },
  { t: 14, title: "Claim figures" },
  { t: 21, title: "Line-by-line comparison" },
  { t: 29, title: "Possible discrepancy" },
  { t: 38, title: "Grievance, checked and approved" },
];

// The dev server answers unknown paths with index.html (200), so a file only counts if its content type matches.
async function exists(url, type) {
  try {
    const r = await fetch(url, { method: "HEAD" });
    return r.ok && (r.headers.get("content-type") || "").startsWith(type);
  } catch {
    return false;
  }
}

function fmt(s) {
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
}

/**
 * Product demo. Silent video, so it may autoplay muted and loop while at least 40% visible; it pauses when it leaves.
 * Nothing loads until the frame is near the viewport. Reduced motion: poster only until the visitor presses play.
 * The frame keeps its aspect ratio from first paint (16:9, or 4:5 for the mobile cut), so nothing shifts.
 * The frame widens from an inset as it scrolls in (GSAP); the controls are Motion.
 */
export default function DemoVideo() {
  const reduce = useReducedMotion();
  const ref = useRef(null);
  const frame = useRef(null);
  const video = useRef(null);
  const userPaused = useRef(false);
  const [near, setNear] = useState(false);
  const [media, setMedia] = useState({ checked: false, video: false, webm: false, poster: false, mobile: false });
  const [meta, setMeta] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [failed, setFailed] = useState(false);

  useGsap(ref, () => {
    gsap.fromTo(frame.current, { clipPath: "inset(6% 7% 6% 7% round 28px)" }, { clipPath: "inset(0% 0% 0% 0% round 18px)", ease: "none", scrollTrigger: { trigger: frame.current, start: "top 92%", end: "top 30%", scrub: 0.5 } });
  });

  // load nothing until the frame is within ~one screen
  useEffect(() => {
    const el = frame.current;
    if (!el) return undefined;
    const io = new IntersectionObserver(([e]) => e.isIntersecting && setNear(true), { rootMargin: "600px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!near) return undefined;
    let alive = true;
    const small = window.matchMedia("(max-width: 640px)").matches;
    Promise.all([exists(MEDIA.mp4, "video"), exists(MEDIA.webm, "video"), exists(MEDIA.poster, "image"), small ? exists(MEDIA.mobile, "video") : false]).then(([v, w, p, m]) => {
      if (alive) setMedia({ checked: true, video: v || w, mp4: v, webm: w, poster: p, mobile: m });
    });
    fetch(MEDIA.meta)
      .then((r) => (r.ok && (r.headers.get("content-type") || "").includes("json") ? r.json() : null))
      .then((j) => alive && j && Array.isArray(j.chapters) && setMeta(j))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [near]);

  const ready = media.checked && media.video && !failed;
  const chapters = meta?.chapters?.length ? meta.chapters : FALLBACK_CHAPTERS;
  const duration = meta?.duration_s || 0;
  const tall = media.mobile && ready;
  const sources = [tall && [MEDIA.mobile, "video/mp4"], media.webm && [MEDIA.webm, "video/webm"], media.mp4 && [MEDIA.mp4, "video/mp4"]].filter(Boolean);

  // autoplay (muted) while in view; never when reduced motion is set, never after the visitor paused it
  useEffect(() => {
    const el = frame.current;
    if (!ready || reduce || !el) return undefined;
    const io = new IntersectionObserver(
      ([e]) => {
        const v = video.current;
        if (!v) return;
        if (e.intersectionRatio >= 0.4 && !userPaused.current) v.play().catch(() => {});
        else if (e.intersectionRatio < 0.4) v.pause();
      },
      { threshold: [0, 0.4, 0.7] }
    );
    io.observe(el);
    return () => io.disconnect();
  }, [ready, reduce]);

  const toggle = useCallback(() => {
    const v = video.current;
    if (!v) return;
    if (v.paused) {
      userPaused.current = false;
      v.play().catch(() => {});
    } else {
      userPaused.current = true;
      v.pause();
    }
  }, []);

  const seek = (t) => {
    const v = video.current;
    if (!v) return;
    v.currentTime = t;
    if (v.paused) {
      userPaused.current = false;
      v.play().catch(() => {});
    }
  };

  const fullscreen = () => {
    const v = video.current;
    if (!v) return;
    if (document.fullscreenElement) document.exitFullscreen?.();
    else if (v.requestFullscreen) v.requestFullscreen().catch(() => {});
    else v.webkitEnterFullscreen?.();
  };

  const activeIdx = chapters.reduce((a, c, i) => (time >= c.t ? i : a), 0);
  const total = duration || (video.current?.duration ?? 0);

  return (
    <section id="demo" className="ln-sec dv" aria-labelledby="h-demo" ref={ref}>
      <div className="ln-in">
        <div className="ln-head dv-head">
          <h2 id="h-demo" className="ln-h2">
            Watch the sample claim, start to finish
          </h2>
          <p className="ln-lead">Under a minute, no sound. Documents in, the clause found, every line compared, the pharmacy cut flagged, and a grievance drafted and checked, waiting for your approval.</p>
        </div>

        <div className={`dv-frame${tall ? " tall" : ""}`} ref={frame} style={{ aspectRatio: tall ? "4 / 5" : meta?.width && meta?.height ? `${meta.width} / ${meta.height}` : "16 / 9" }}>
          {ready ? (
            <video
              ref={video}
              className="dv-video"
              muted
              loop
              playsInline
              preload={reduce ? "none" : "metadata"}
              poster={media.poster ? MEDIA.poster : undefined}
              aria-describedby="dv-desc"
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
              onError={() => setFailed(true)}
              onClick={toggle}
            >
              {sources.map(([src, type], i) => (
                <source key={src} src={src} type={type} onError={i === sources.length - 1 ? () => setFailed(true) : undefined} />
              ))}
            </video>
          ) : media.poster ? (
            <img className="dv-video" src={MEDIA.poster} alt="" loading="lazy" decoding="async" />
          ) : (
            <div className="dv-ph" aria-hidden="true">
              <LogoMark size={44} reversed />
              <span>{media.checked ? "The demo video isn't available right now" : "Loading the demo"}</span>
            </div>
          )}

        </div>

          {ready ? (
          <div className="dv-ctrl">
            <motion.button className="dv-btn" onClick={toggle} whileTap={{ scale: 0.92 }} aria-label={playing ? "Pause video" : "Play video"}>
              {playing ? (
                <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
                  <rect x="6" y="5" width="4" height="14" rx="1" fill="currentColor" />
                  <rect x="14" y="5" width="4" height="14" rx="1" fill="currentColor" />
                </svg>
              ) : (
                <Icon name="play" size={16} fill="fill" />
              )}
            </motion.button>
            <span className="dv-time mono" aria-hidden="true">
              {fmt(time)}
              {total ? ` / ${fmt(total)}` : ""}
            </span>
            <span className="dv-chap" aria-live="off">
              {chapters[activeIdx]?.title}
            </span>
            <span className="dv-silent">No sound</span>
            <motion.button className="dv-btn" onClick={fullscreen} whileTap={{ scale: 0.92 }} aria-label="Full screen">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
              </svg>
            </motion.button>
          </div>
        ) : null}

        <ol className="dv-chapters" aria-label="Chapters">
          {chapters.map((c, i) => {
            const next = chapters[i + 1]?.t ?? total;
            const p = i < activeIdx ? 1 : i === activeIdx && next > c.t ? Math.min(1, Math.max(0, (time - c.t) / (next - c.t))) : 0;
            return (
              <li key={c.t}>
                <button onClick={() => seek(c.t)} disabled={!ready} aria-current={ready && i === activeIdx ? "step" : undefined}>
                  <span className="dv-bar" aria-hidden="true">
                    <span style={{ transform: `scaleX(${ready ? p : 0})` }} />
                  </span>
                  <span className="mono dv-t">{fmt(c.t)}</span>
                  <span>{c.title}</span>
                </button>
              </li>
            );
          })}
        </ol>
        <p id="dv-desc" className="dv-desc">
          Silent animation of the sample claim (synthetic data): the bill, the settlement letter and the policy arrive; clause §4.3 is highlighted; the claim's figures appear; each line is compared; the pharmacy line, halved by ₹7,500, is flagged with ₹6,750 possibly owed; a grievance is drafted, its figures are checked, and it waits for Approve &amp; send; finally, the escalation route if the insurer doesn't resolve it.
        </p>
      </div>
    </section>
  );
}
