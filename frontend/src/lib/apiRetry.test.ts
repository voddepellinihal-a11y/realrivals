import { describe, expect, it } from "vitest";
import { shouldAttemptRefresh } from "./apiRetry";

describe("shouldAttemptRefresh", () => {
  it("refreshes once for an expired session on a protected endpoint", () => {
    expect(shouldAttemptRefresh(401, "/routines", false)).toBe(true);
    expect(shouldAttemptRefresh(401, "/routines", true)).toBe(false);
  });

  it("never refreshes for auth endpoints or other failures", () => {
    expect(shouldAttemptRefresh(401, "/auth/login", false)).toBe(false);
    expect(shouldAttemptRefresh(403, "/routines", false)).toBe(false);
  });
});
