// Uploading a new claim from the app: which name each chosen file is saved under, and what the claim is called.
// The launcher (claimaudit/webapi.py upload_case) accepts exactly these names and writes them as cases/<id>/.

export const UPLOAD_NAMES = ["claim.json", "bill.csv", "bill.pdf", "settlement.csv", "settlement.pdf", "estimate.json", "quote.csv"];
export const UPLOAD_LABEL = {
  "claim.json": "Claim details",
  "bill.csv": "Hospital bill (CSV)",
  "bill.pdf": "Hospital bill (PDF)",
  "settlement.csv": "Insurer's settlement (CSV)",
  "settlement.pdf": "Insurer's settlement letter (PDF)",
  "estimate.json": "Estimate details",
  "quote.csv": "Hospital quote (CSV)",
};
export const MAX_UPLOAD_BYTES = 16_000_000; // all files of one claim, the launcher's limit
const CASE_ID = /^[A-Za-z0-9_-]{1,64}$/;
// results and working files of an earlier audit: a new claim starts from its inputs only (RUBRIC, two-minute path)
const NOT_INPUT = /expected|audit|override|facts|reply|answer|extract/;

/** The name a chosen file is most likely meant to be saved as, or "" when it is not a claim input. */
export function guessName(fileName) {
  const n = String(fileName || "").toLowerCase().split(/[\\/]/).pop();
  if (UPLOAD_NAMES.includes(n)) return n;
  if (NOT_INPUT.test(n)) return "";
  const ext = n.includes(".") ? n.split(".").pop() : "";
  if (ext === "json") return /estimate|quote/.test(n) ? "estimate.json" : "claim.json";
  if (ext === "csv") return /settle|letter|insurer|deduct/.test(n) ? "settlement.csv" : /quote|estimate/.test(n) ? "quote.csv" : "bill.csv";
  if (ext === "pdf") return /settle|letter|insurer|deduct/.test(n) ? "settlement.pdf" : "bill.pdf";
  return "";
}

/** One name per file, in order. A second file that guesses an already used name is left for the person to place. */
export function assignNames(fileNames, taken = []) {
  const used = new Set(taken.filter(Boolean));
  return fileNames.map((f) => {
    const g = guessName(f);
    if (!g || used.has(g)) return "";
    used.add(g);
    return g;
  });
}

/** A folder name made from any text: "JUDGE 1 / normal" -> "JUDGE-1-normal". Empty when nothing usable is left. */
export function slug(text) {
  return String(text ?? "")
    .trim()
    .replace(/[^A-Za-z0-9_-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64)
    .replace(/-+$/, "");
}

/** The claim's name: its claim_id when claim.json has one (RUBRIC: the folder is named after it), else a dated one. */
export function caseIdFrom(claimText, now = new Date()) {
  try {
    const claim = JSON.parse(String(claimText || "").replace(/^\uFEFF/, ""));
    const id = claim && typeof claim === "object" && ["string", "number"].includes(typeof claim.claim_id) ? slug(claim.claim_id) : "";
    if (id) return id;
  } catch {
    /* not JSON: the audit flags it; the upload still needs a name */
  }
  const p = (n) => String(n).padStart(2, "0");
  return `claim-${p(now.getHours())}${p(now.getMinutes())}${p(now.getSeconds())}`;
}

/**
 * Why this upload can't be sent yet, in words for the person; "" when it can.
 * items: [{ name (saved as, "" = leave out), size }], existing: case ids already in the app.
 */
export function uploadProblem(caseId, items, existing = []) {
  const chosen = items.filter((i) => i.name);
  if (!chosen.length) return "Choose the claim's files.";
  const seen = new Set();
  for (const i of chosen) {
    if (seen.has(i.name)) return `Two files are set to be saved as ${i.name}. Change one of them.`;
    seen.add(i.name);
  }
  const total = chosen.reduce((n, i) => n + (Number(i.size) || 0), 0);
  if (total > MAX_UPLOAD_BYTES) return `These files are ${(total / 1e6).toFixed(1)} MB together. An upload takes at most ${MAX_UPLOAD_BYTES / 1e6} MB.`;
  if (!caseId) return "Give the claim a name.";
  if (!CASE_ID.test(caseId)) return "The name may use only letters, digits, - and _, up to 64 characters.";
  if (existing.some((e) => String(e).toLowerCase() === caseId.toLowerCase())) return `A claim named ${caseId} already exists. Choose another name.`;
  return "";
}

/** A reminder that does not block the upload: the audit will stop on a claim with no details or no bill. */
export function uploadWarning(items) {
  const names = new Set(items.map((i) => i.name).filter(Boolean));
  if (!names.size) return "";
  if (names.has("estimate.json") || names.has("quote.csv")) {
    return names.has("estimate.json") && names.has("quote.csv") ? "" : "An estimate needs both estimate.json and quote.csv.";
  }
  if (!names.has("claim.json")) return "There is no claim.json. The audit will stop and say what is missing.";
  if (!names.has("bill.csv") && !names.has("bill.pdf")) return "There is no bill. The audit will stop and say what is missing.";
  return "";
}

/** File or Blob -> base64 text, in chunks so a 10 MB PDF does not overflow the call stack. */
export async function toBase64(blob) {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}
