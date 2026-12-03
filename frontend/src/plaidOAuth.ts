// Returning from a bank's own sign-in page (OAuth, ADR-016).
//
// Banks like Chase sign the owner in on their own site. On a desktop Plaid Link does that in a
// popup and nothing here is involved. On a phone it can instead send the whole page to the
// bank, which then comes back to `{site}/oauth/plaid?oauth_state_id=…`. Plaid's rule for that
// return: open Link again with the *same* Link token, plus the full URL the page came back on.
// So the token (short-lived and single-session; never an access token) is kept in
// localStorage for the length of that round trip, and nothing else. localStorage, not
// sessionStorage: a bank's app can hand the owner back in a new tab. It expires after an hour
// and is removed as soon as Link finishes.

export const OAUTH_RETURN_PATH = "/oauth/plaid";
const KEY = "ledgerly.plaidLinkSession";
const MAX_AGE_MS = 60 * 60 * 1000;

export type SavedMode = { mode: "link" } | { mode: "update"; itemId: string };

interface Saved {
  token: string;
  mode: SavedMode;
  savedAt: number;
}

export interface OAuthReturn {
  token: string;
  mode: SavedMode;
  receivedRedirectUri: string;
}

/** Remember the Link session that is about to open, in case the bank's sign-in leaves the page. */
export function rememberLinkSession(token: string, mode: SavedMode, now = Date.now()): void {
  try {
    localStorage.setItem(KEY, JSON.stringify({ token, mode, savedAt: now }));
  } catch {
    // Storage blocked: the popup flow still works; only a full-page bank sign-in can't resume.
  }
}

/** The session to resume, if this page load is the bank sending the owner back. */
export function oauthReturn(
  location: Location = window.location,
  now = Date.now(),
): OAuthReturn | null {
  if (location.pathname !== OAUTH_RETURN_PATH ||
      !new URLSearchParams(location.search).get("oauth_state_id")) {
    // Not a bank return, so nothing saved is wanted: a session left by a closed tab goes.
    forgetLinkSession();
    return null;
  }
  let saved: unknown;
  try {
    saved = JSON.parse(localStorage.getItem(KEY) ?? "null");
  } catch {
    saved = null;
  }
  if (!isSaved(saved) || now - saved.savedAt > MAX_AGE_MS || saved.savedAt > now) {
    forgetLinkSession();
    return null;
  }
  return { token: saved.token, mode: saved.mode, receivedRedirectUri: location.href };
}

/**
 * The bank return to carry through a sign-in, if this page is one. When the owner's Ledgerly
 * session has lapsed during the bank's sign-in, signing in again would otherwise land on "/"
 * and drop the return that Link needs to finish.
 */
export function bankReturnToKeep(location: Location = window.location): string | undefined {
  if (location.pathname !== OAUTH_RETURN_PATH ||
      !new URLSearchParams(location.search).get("oauth_state_id")) {
    return undefined;
  }
  return location.pathname + location.search;
}

/** Where the address bar goes after a sign-in: a bank return carried through it, or "/". */
export function pathAfterSignIn(state: unknown): string {
  if (typeof state !== "string" || !state.startsWith(`${OAUTH_RETURN_PATH}?`)) return "/";
  const url = new URL(state, "https://ledgerly.invalid");
  if (url.origin !== "https://ledgerly.invalid" || url.pathname !== OAUTH_RETURN_PATH ||
      !url.searchParams.get("oauth_state_id")) {
    return "/";
  }
  return url.pathname + url.search;
}

/** Drop any saved Link session (stale, invalid or finished). */
export function forgetLinkSession(): void {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // nothing to clean up
  }
}

/** Forget the session and put the address bar back on the app's root. */
export function finishOAuthReturn(): void {
  forgetLinkSession();
  if (window.location.pathname === OAUTH_RETURN_PATH) {
    window.history.replaceState({}, document.title, "/");
  }
}

function isSaved(value: unknown): value is Saved {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  const mode = v.mode as Record<string, unknown> | undefined;
  return (
    typeof v.savedAt === "number" &&
    typeof v.token === "string" &&
    v.token.length > 0 &&
    typeof mode === "object" &&
    mode !== null &&
    (mode.mode === "link" || (mode.mode === "update" && typeof mode.itemId === "string"))
  );
}
