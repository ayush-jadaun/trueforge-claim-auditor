// The local approval code, asked for in the app instead of a browser prompt(). The launcher prints the code when it
// starts; the page keeps it in memory only (src/lib/api.js) and asks again after a wrong code or a reload.
import { useEffect, useRef, useState } from "react";
import { setApprovalCodeAsker } from "../lib/api.js";
import { Icon } from "./Icons.jsx";

export default function CodePromptHost() {
  const [ask, setAsk] = useState(null); // { resolve } while the dialog is open
  const [code, setCode] = useState("");
  const input = useRef(null);
  const returnTo = useRef(null);

  useEffect(() => {
    setApprovalCodeAsker(
      () =>
        new Promise((resolve) => {
          returnTo.current = document.activeElement;
          setCode("");
          setAsk({ resolve });
        })
    );
    return () => setApprovalCodeAsker(null);
  }, []);

  useEffect(() => {
    if (ask && input.current) input.current.focus();
  }, [ask]);

  if (!ask) return null;
  const done = (value) => {
    ask.resolve(value);
    setAsk(null);
    if (returnTo.current && returnTo.current.focus) returnTo.current.focus();
  };

  return (
    <div className="code-dialog-back" onPointerDown={(e) => e.target === e.currentTarget && done("")}>
      <form
        className="code-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="code-title"
        aria-describedby="code-help"
        onSubmit={(e) => {
          e.preventDefault();
          if (code.trim()) done(code.trim());
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            done("");
          }
        }}
      >
        <span className="ico-tile" aria-hidden="true">
          <Icon name="lock" size={19} width={1.9} />
        </span>
        <div className="stack" style={{ gap: 6 }}>
          <h2 id="code-title">Enter the approval code</h2>
          <p id="code-help">The launcher printed an approval code in its terminal when it started. The code changes each time the launcher restarts, and you're asked for it once per page load.</p>
        </div>
        <label className="field">
          Approval code
          <input ref={input} className="input code-input" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" spellCheck={false} placeholder="Paste the code from the terminal" />
        </label>
        <div className="code-dialog-actions">
          <button type="button" className="btn btn-outline btn-md" onClick={() => done("")}>
            Cancel
          </button>
          <button type="submit" className="btn btn-primary btn-md" disabled={!code.trim()}>
            Continue
          </button>
        </div>
      </form>
    </div>
  );
}
