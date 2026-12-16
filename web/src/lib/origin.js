// The page the person was on before they opened a reference page (the policy wording).
//
// The wording is reached from a chat, a claim, an approval and the new-chat screen, and its own links move the address
// (every section link adds a history entry), so the browser's Back button is a poor way out of it. The app remembers
// the last page that was not a reference page, and the wording offers a link straight back to it.

const KEY = "bimaaudit.origin";

/** Reference pages are never an origin: going "back" to one would not leave it. */
const isReference = (pathname) => pathname === "/policy" || pathname.startsWith("/policy/") || pathname === "/welcome";

const LABELS = [
  [/^\/(chat|session)\//, "Back to chat"],
  [/^\/claims\/[^/]+/, "Back to claim"],
  [/^\/(claims|board)\/?$/, "Back to claims"],
  [/^\/approvals/, "Back to approvals"],
  [/^\/escalations/, "Back to escalations"],
  [/^\/batch/, "Back to batch inbox"],
  [/^\/overview/, "Back to overview"],
  [/^\/settings/, "Back to settings"],
  [/^\/$/, "Back to new chat"],
];

/** `{ to, label }` for a page that can be returned to, or null for a reference page or an unknown address. */
export function originOf(pathname, search = "") {
  const path = String(pathname || "");
  if (!path.startsWith("/") || isReference(path)) return null;
  const hit = LABELS.find(([re]) => re.test(path));
  return hit ? { to: `${path}${search || ""}`, label: hit[1] } : null;
}

/** Called on every navigation. A reference page leaves the remembered origin as it was. */
export function rememberOrigin(pathname, search = "") {
  const o = originOf(pathname, search);
  if (!o) return;
  try {
    sessionStorage.setItem(KEY, JSON.stringify(o));
  } catch {
    /* private mode: the page simply shows no back link */
  }
}

/** The page to go back to, or null when this tab opened straight on a reference page. */
export function recallOrigin() {
  try {
    const o = JSON.parse(sessionStorage.getItem(KEY) || "null");
    // the stored value is re-derived, so a hand-edited entry cannot point the link outside the app
    if (!o || typeof o.to !== "string") return null;
    const cut = o.to.search(/[?#]/);
    return cut < 0 ? originOf(o.to) : originOf(o.to.slice(0, cut), o.to.slice(cut));
  } catch {
    return null;
  }
}
