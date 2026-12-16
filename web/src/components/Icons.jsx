// Icons and logo, copied from the design files (Sidebar, Logo-Kit, Web-*).

const MARK_B = "M83 22 H133 A50 50 0 0 1 133 122 H139 A50 50 0 0 1 187.01 158.05 A42 42 0 0 0 153.22 222 H35 V70 Z M83 22 L35 70 H83 Z M87 58 H123 A20 20 0 0 1 123 98 H87 Z M87 146 H129 A20 20 0 0 1 129 186 H87 Z";
const MARK_FOLD = "M73 32 V60 H45 Z";
const SEAL_A = "M189 168 A32 32 0 1 1 189 232 A32 32 0 1 1 189 168 Z M174.37 215.0 185.19 185.0H192.8L203.62 215.0H196.96L194.75 208.62H183.22L181.01 215.0ZM185.03 203.35H192.96L189.01 191.74Z";
const SEAL = "M189 168 A32 32 0 1 1 189 232 A32 32 0 1 1 189 168 Z";

export function LogoMark({ size = 22, reversed = false, plainSeal = false }) {
  const ink = reversed ? "#FFFFFF" : "var(--logo-ink)";
  const seal = reversed ? "#7CC4B8" : "var(--logo-seal)";
  return (
    <svg width={size} height={size} viewBox="23 22 210 210" aria-hidden="true">
      <path fill={ink} fillRule="evenodd" d={MARK_B} />
      <path fill={ink} d={MARK_FOLD} />
      <path fill={seal} fillRule="evenodd" d={plainSeal ? SEAL : SEAL_A} />
    </svg>
  );
}

export function BotAvatar() {
  return (
    <span className="bot-avatar">
      <LogoMark size={18} reversed plainSeal />
    </span>
  );
}

const P = {
  chat: "M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z",
  home: "M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  board: "M4 4h5v16H4zM10 4h5v10h-5zM16 4h4v13h-4z",
  approve: "M9 12l2 2 4-4M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
  esc: "M4 19h16M6 15l4-4 3 3 5-6",
  batch: "M4 6h16M4 12h16M4 18h10",
  list: "M4 6h16M4 12h16M4 18h16",
  sliders: "M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M15 4v4M9 10v4M17 16v4",
  check: "M5 12l5 5 9-10",
  plus: "M12 5v14M5 12h14",
  up: "M12 19V5M6 11l6-6 6 6",
  clip: "M21 11.5l-8.5 8.5a5 5 0 0 1-7-7L14 4.5a3.5 3.5 0 0 1 5 5L10.5 18a2 2 0 0 1-3-3L15 7.5",
  download: "M12 4v11M7 10l5 5 5-5M5 20h14",
  upload: "M12 16V4M7 9l5-5 5 5M5 20h14",
  play: "M7 5l12 7-12 7z",
  warn: "M12 8v5M12 17h.01M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  room: "M3 20V9l9-5 9 5v11M3 20h18M8 20v-6h8v6",
  pie: "M12 3v18M12 12h9",
  pct: "M19 5 5 19M7 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  bulb: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z",
  ext: "M7 17 17 7M9 7h8v8",
  code: "M8 7l-5 5 5 5M16 7l5 5-5 5",
  clock: "M12 7v5l3 2",
  mail: "M4 6h16v12H4zM4 7l8 6 8-6",
  gov: "M3 10 12 4l9 6H3zM6 10v8M10 10v8M14 10v8M18 10v8M4 20h16",
  doc: "M7 3h7l5 5v13H7zM14 3v5h5",
  q: "M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6M12 17h.01",
  bell: "M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 20a2 2 0 0 0 4 0",
  x: "M6 6l12 12M18 6 6 18",
  chev: "M6 9l6 6 6-6",
  back: "M15 6l-6 6 6 6",
  go: "M5 12h14M13 6l6 6-6 6",
  refresh: "M20 11a8 8 0 0 0-14.3-4.5L4 8M4 4v4h4M4 13a8 8 0 0 0 14.3 4.5L20 16M20 20v-4h-4",
  lock: "M7 11V8a5 5 0 0 1 10 0v3M6 11h12a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1z",
  panel: "M9 4v16",
};

export function Icon({ name, size = 16, stroke = "currentColor", width = 2, fill = "none", style, className }) {
  const extra =
    name === "search" ? (
      <>
        <circle cx="11" cy="11" r="7" />
        <path d="M20 20l-3.5-3.5" />
      </>
    ) : name === "panel" ? (
      <>
        <rect x="3" y="4" width="18" height="16" rx="2" />
        <path d={P.panel} />
      </>
    ) : name === "pie" ? (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d={P.pie} />
      </>
    ) : name === "clock" ? (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d={P.clock} />
      </>
    ) : name === "q" ? (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d={P.q} />
      </>
    ) : (
      <path d={P[name] || ""} />
    );
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill={name === "play" && fill === "fill" ? "currentColor" : fill} stroke={name === "play" && fill === "fill" ? "none" : stroke} strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={style} className={className}>
      {extra}
    </svg>
  );
}

export const Check = ({ size = 15, width = 2.6, color = "var(--teal)" }) => <Icon name="check" size={size} width={width} stroke={color} />;
