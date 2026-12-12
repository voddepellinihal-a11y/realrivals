export type AuthDeepLink = {
  view: "verify-email" | "reset-password" | null;
  token: string;
};

/** Read the emailed link directly; tokens are never logged. */
export function parseAuthDeepLink(pathname: string, search: string): AuthDeepLink {
  const path = pathname.replace(/\/+$/, "");
  const token = new URLSearchParams(search).get("token") ?? "";
  if (path === "/verify-email") return { view: "verify-email", token };
  if (path === "/reset-password") return { view: "reset-password", token };
  return { view: null, token };
}
