import { Fragment } from "react";
import { cardsToText, moneyParts, separateTables, tableRows, unescapeMarkdown } from "../lib/format.js";
import { useAutosize } from "../lib/hooks.js";

export function Pill({ tone = "neutral", size, children, dot, title }) {
  return (
    <span className={`pill pill-${tone}${size ? ` ${size}` : ""}`} title={title}>
      {dot ? <span className="dot" style={{ width: 7, height: 7, background: dot }} /> : null}
      {children}
    </span>
  );
}

/** Text with every ₹ figure set in mono (optionally as a checked .fig chip). Text only, never HTML. */
export function MoneyText({ text, fig = false, bad = [], className }) {
  const badSet = new Set((bad || []).map((v) => Math.round(Number(v))));
  return (
    <>
      {moneyParts(text).map((p, i) =>
        p.money ? (
          <span key={i} className={fig ? `fig${badSet.has(Math.round(p.value)) ? " bad" : ""}` : `money${className ? ` ${className}` : ""}`}>
            {p.text}
          </span>
        ) : (
          <Fragment key={i}>{p.text}</Fragment>
        )
      )}
    </>
  );
}

/** **bold** inside a line, as React nodes. */
function inline(line, fig) {
  const parts = String(line).split(/(\*\*[^*]+\*\*)/g);
  return parts.map((s, i) =>
    s.startsWith("**") && s.endsWith("**") && s.length > 4 ? (
      <b key={i}>
        <MoneyText text={s.slice(2, -2)} fig={fig} />
      </b>
    ) : (
      <MoneyText key={i} text={s.replace(/`([^`]+)`/g, "$1")} fig={fig} />
    )
  );
}

/** Model or file text rendered safely: paragraphs, "- " bullets, **bold**, headings stripped of #. */
export function RichText({ text, fig = false, className = "prose" }) {
  const blocks = separateTables(unescapeMarkdown(cardsToText(text)).replace(/\r\n/g, "\n"))
    .split(/\n{2,}/)
    .map((b) => b.trim())
    .filter(Boolean);
  return (
    <div className={className}>
      {blocks.map((b, i) => {
        const lines = b.split("\n");
        const table = tableRows(lines);
        if (table) {
          return (
            <div key={i} style={{ overflowX: "auto" }}>
              <table style={{ borderCollapse: "collapse", fontSize: 13, overflowWrap: "normal", wordBreak: "normal" }}>
                <tbody>
                  {table.map((cells, j) => (
                    <tr key={j} style={j ? undefined : { fontWeight: 600 }}>
                      {cells.map((c, k) => (
                        <td key={k} style={{ padding: "3px 8px", borderBottom: "1px solid var(--line)", verticalAlign: "top" }}>{inline(c, fig)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        if (lines.every((l) => /^\s*([-*•]|\d+\.)\s+/.test(l))) {
          return (
            <ul key={i}>
              {lines.map((l, j) => (
                <li key={j}>{inline(l.replace(/^\s*([-*•]|\d+\.)\s+/, ""), fig)}</li>
              ))}
            </ul>
          );
        }
        return (
          <p key={i} style={{ whiteSpace: "pre-wrap" }}>
            {lines.map((l, j) => (
              <Fragment key={j}>
                {j ? "\n" : null}
                {inline(l.replace(/^#{1,6}\s+/, ""), fig)}
              </Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
}

/**
 * A one-line text box that grows with what you type (up to 6 lines, then it scrolls), so a long note or answer is
 * never cut off inside a single-line input. onEnter: Enter sends, Shift+Enter starts a new line.
 */
export function AutoTextarea({ className = "", onEnter, onKeyDown, ...props }) {
  const ref = useAutosize(props.value);
  return (
    <textarea
      ref={ref}
      rows={1}
      className={`textarea auto${className ? ` ${className}` : ""}`}
      onKeyDown={(e) => {
        if (onKeyDown) onKeyDown(e);
        if (onEnter && e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
          e.preventDefault();
          onEnter(e);
        }
      }}
      {...props}
    />
  );
}

export function Skeleton({ h = 16, w = "100%", r, style }) {
  return <div className="skel" style={{ height: h, width: w, borderRadius: r, ...style }} />;
}

export function SkeletonCard({ lines = 3 }) {
  return (
    <div className="card card-pad" aria-busy="true" aria-label="Loading">
      <Skeleton h={18} w="40%" />
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} h={14} w={`${90 - i * 12}%`} />
      ))}
    </div>
  );
}

export function Empty({ title, children, action }) {
  return (
    <div className="empty">
      {title ? <b>{title}</b> : null}
      {children ? <span>{children}</span> : null}
      {action || null}
    </div>
  );
}

export function Spinner({ label }) {
  return (
    <span className="row" style={{ gap: 8 }}>
      <span className="spin" aria-hidden="true" />
      {label ? <span>{label}</span> : null}
    </span>
  );
}

export function ErrorNote({ error, prefix }) {
  if (!error) return null;
  const msg = typeof error === "string" ? error : error.message || "Something went wrong";
  return (
    <p className="err" role="alert">
      {prefix ? `${prefix}: ` : ""}
      {msg}
    </p>
  );
}

export function FileBadge({ name }) {
  const ext = String(name || "").split(".").pop().toUpperCase();
  return <span className={`filebadge${ext === "PDF" ? " pdf" : ""}`}>{ext === name?.toUpperCase() ? "FILE" : ext}</span>;
}
