// Upload a new claim from the app: choose its files, check what each is saved as, name it, then audit it.
// The launcher writes them as cases/<name>/, exactly the folder a person would otherwise make by hand.
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api.js";
import { MAX_UPLOAD_BYTES, UPLOAD_LABEL, UPLOAD_NAMES, assignNames, caseIdFrom, toBase64, uploadProblem, uploadWarning } from "../lib/upload.js";
import { Icon } from "./Icons.jsx";
import { ErrorNote } from "./ui.jsx";

const size = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : n >= 1000 ? `${Math.round(n / 1000)} kB` : `${n} B`);

/** onDone({ case_id, files }, audit): the claim is saved; audit says whether to start its audit straight away. */
export default function UploadClaim({ existing, onClose, onDone }) {
  const [items, setItems] = useState([]); // { key, file, name: saved as ("" = leave out) }
  const [caseId, setCaseId] = useState("");
  const [named, setNamed] = useState(false); // the person typed a name: stop suggesting one
  const [busy, setBusy] = useState(null); // "audit" | "only" while sending
  const [error, setError] = useState(null);
  const picker = useRef(null);
  const next = useRef(0);

  useEffect(() => {
    if (picker.current) picker.current.focus();
  }, []);

  // suggest the claim's name from claim.json (or estimate.json) until the person types their own
  const details = items.find((i) => i.name === "claim.json") || items.find((i) => i.name === "estimate.json");
  useEffect(() => {
    if (named) return undefined;
    let stop = false;
    if (!details) {
      setCaseId("");
      return undefined;
    }
    details.file.text().then(
      (t) => !stop && setCaseId(caseIdFrom(t)),
      () => !stop && setCaseId(caseIdFrom(""))
    );
    return () => {
      stop = true;
    };
  }, [details && details.key, named]); // eslint-disable-line react-hooks/exhaustive-deps

  function add(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    setError(null);
    setItems((prev) => {
      const names = assignNames(files.map((f) => f.name), prev.map((i) => i.name));
      return [...prev, ...files.map((file, i) => ({ key: next.current++, file, name: names[i] }))];
    });
  }

  const sized = items.map((i) => ({ name: i.name, size: i.file.size }));
  const problem = uploadProblem(caseId.trim(), sized, existing);
  const warning = problem ? "" : uploadWarning(sized);
  const left = items.filter((i) => !i.name).length;

  async function send(audit) {
    if (problem || busy) return;
    setBusy(audit ? "audit" : "only");
    setError(null);
    try {
      const files = [];
      for (const i of items.filter((x) => x.name)) files.push({ name: i.name, data: await toBase64(i.file) });
      onDone(await api.uploadCase(caseId.trim(), files), audit);
    } catch (e) {
      setError(e);
      setBusy(null);
    }
  }

  return (
    <div className="code-dialog-back" onPointerDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <form
        className="code-dialog upload-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="upload-title"
        aria-describedby="upload-help"
        onSubmit={(e) => {
          e.preventDefault();
          send(true);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape" && !busy) {
            e.stopPropagation();
            onClose();
          }
        }}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          if (!busy) add(e.dataTransfer.files);
        }}
      >
        <div className="stack" style={{ gap: 6 }}>
          <h2 id="upload-title">Upload a claim</h2>
          <p id="upload-help">
            Choose the claim's files together: <span className="mono">claim.json</span> and the bill (<span className="mono">bill.csv</span> or <span className="mono">bill.pdf</span>), plus the insurer's settlement if there is one. Synthetic data only.
          </p>
        </div>

        <input ref={picker} type="file" multiple accept=".json,.csv,.pdf" className="sr" id="upload-files" disabled={!!busy} onChange={(e) => (add(e.target.files), (e.target.value = ""))} />
        <label htmlFor="upload-files" className={`upload-drop${busy ? " off" : ""}`}>
          <Icon name="upload" size={18} width={1.9} />
          <span>{items.length ? "Add more files" : "Choose files, or drop them here"}</span>
        </label>

        {items.length ? (
          <ul className="upload-files">
            {items.map((i) => (
              <li key={i.key} className={i.name ? "" : "out"}>
                <span className="upload-file" title={i.file.name}>
                  <b>{i.file.name}</b>
                  <small>{size(i.file.size)}</small>
                </span>
                <label className="sr" htmlFor={`as-${i.key}`}>
                  Save {i.file.name} as
                </label>
                <select id={`as-${i.key}`} className="input upload-as" value={i.name} disabled={!!busy} onChange={(e) => setItems((prev) => prev.map((x) => (x.key === i.key ? { ...x, name: e.target.value } : x)))}>
                  <option value="">Leave out</option>
                  {UPLOAD_NAMES.map((n) => (
                    <option key={n} value={n}>
                      {n} · {UPLOAD_LABEL[n]}
                    </option>
                  ))}
                </select>
                <button type="button" className="chip-x" aria-label={`Remove ${i.file.name}`} disabled={!!busy} onClick={() => setItems((prev) => prev.filter((x) => x.key !== i.key))}>
                  <Icon name="x" size={11} width={2.6} />
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        {left ? (
          <span className="upload-note">
            {left === 1 ? "One file is" : `${left} files are`} left out. A new claim starts from its inputs only; pick a name for a file to include it.
          </span>
        ) : null}

        <label className="field">
          Claim name
          <input
            className="input"
            value={caseId}
            maxLength={64}
            autoComplete="off"
            spellCheck={false}
            disabled={!!busy}
            placeholder="Letters, digits, - and _"
            onChange={(e) => (setNamed(true), setCaseId(e.target.value))}
          />
          <span className="hint">
            The audit instruction will be <span className="mono">Audit claim {caseId.trim() || "<name>"}</span>.
          </span>
        </label>

        {items.length && problem ? (
          <span className="upload-note warn" role="status">
            {problem}
          </span>
        ) : warning ? (
          <span className="upload-note warn" role="status">
            {warning}
          </span>
        ) : null}
        <ErrorNote error={error} prefix="Couldn't upload the claim" />

        <div className="code-dialog-actions">
          <button type="button" className="btn btn-outline btn-md" disabled={!!busy} onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="btn btn-outline btn-md" disabled={!!problem || !!busy} onClick={() => send(false)}>
            {busy === "only" ? "Uploading…" : "Upload only"}
          </button>
          <button type="submit" className="btn btn-primary btn-md" disabled={!!problem || !!busy}>
            {busy === "audit" ? "Uploading…" : "Upload and audit"}
          </button>
        </div>
        <span className="upload-note">Up to {MAX_UPLOAD_BYTES / 1e6} MB in total. An existing claim is never replaced.</span>
      </form>
    </div>
  );
}
