import { afterEach, describe, expect, it } from "vitest";
import { bankReturnToKeep, oauthReturn, pathAfterSignIn, rememberLinkSession } from "./plaidOAuth";

const KEY = "ledgerly.plaidLinkSession";
const at = (href: string) => new URL(href) as unknown as Location;
const RETURN = "https://app.example/oauth/plaid?oauth_state_id=abc";

describe("plaidOAuth", () => {
  afterEach(() => localStorage.clear());

  it("resumes a fresh session on the bank's return", () => {
    rememberLinkSession("link-1", { mode: "link" }, 1_000);
    expect(oauthReturn(at(RETURN), 2_000)?.token).toBe("link-1");
  });

  it("forgets a session that is too old to resume", () => {
    rememberLinkSession("link-1", { mode: "link" }, 0);
    expect(oauthReturn(at(RETURN), 2 * 60 * 60 * 1000)).toBeNull();
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it("forgets a session left behind when the page is not a bank return", () => {
    rememberLinkSession("link-1", { mode: "link" }, 1_000);
    expect(oauthReturn(at("https://app.example/"), 2_000)).toBeNull();
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it("carries a bank return through a sign-in and back", () => {
    const kept = bankReturnToKeep(at(RETURN));
    expect(kept).toBe("/oauth/plaid?oauth_state_id=abc");
    expect(pathAfterSignIn(kept)).toBe("/oauth/plaid?oauth_state_id=abc");
  });

  it("carries nothing from an ordinary page", () => {
    expect(bankReturnToKeep(at("https://app.example/"))).toBeUndefined();
    expect(bankReturnToKeep(at("https://app.example/oauth/plaid"))).toBeUndefined();
    expect(pathAfterSignIn(undefined)).toBe("/");
  });

  it("sends anything else in the sign-in state to the root", () => {
    for (const state of ["/settings", "//evil.example/oauth/plaid?oauth_state_id=x",
                         "/oauth/plaid?x=1", "/oauth/plaid/../x?oauth_state_id=1", 42]) {
      expect(pathAfterSignIn(state)).toBe("/");
    }
  });
});
