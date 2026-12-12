import { describe, expect, it } from "vitest";
import { parseAuthDeepLink } from "./deepLink";

describe("parseAuthDeepLink", () => {
  it("routes a verification link and extracts the token", () => {
    expect(parseAuthDeepLink("/verify-email", "?token=abc123")).toEqual({
      view: "verify-email",
      token: "abc123",
    });
  });

  it("routes a reset link with a trailing slash", () => {
    expect(parseAuthDeepLink("/reset-password/", "?token=xyz")).toEqual({
      view: "reset-password",
      token: "xyz",
    });
  });

  it("ignores unknown routes and missing tokens", () => {
    expect(parseAuthDeepLink("/dashboard", "")).toEqual({ view: null, token: "" });
    expect(parseAuthDeepLink("/reset-password", "")).toEqual({
      view: "reset-password",
      token: "",
    });
  });
});
