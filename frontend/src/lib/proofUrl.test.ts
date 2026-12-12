import { describe, expect, it } from "vitest";
import { safeProofUrl } from "./proofUrl";

describe("safeProofUrl", () => {
  it("allows https and http links", () => {
    expect(safeProofUrl("https://example.com/a.png", "link").kind).toBe("link");
    expect(safeProofUrl("http://example.com/a.png", "photo").kind).toBe("link");
  });

  it("allows supported image data urls for photo proofs", () => {
    expect(safeProofUrl("data:image/png;base64,iVBORw0KGgo=", "photo").kind).toBe("image");
  });

  it("rejects script urls, vbscript, html data urls and malformed urls", () => {
    expect(safeProofUrl("javascript:alert(1)", "link").kind).toBe("invalid");
    expect(safeProofUrl("VBScript:MsgBox(1)", "link").kind).toBe("invalid");
    expect(safeProofUrl("data:text/html,<script>alert(1)</script>", "photo").kind).toBe("invalid");
    expect(safeProofUrl("https://", "link").kind).toBe("invalid");
    expect(safeProofUrl("not a url", "link").kind).toBe("invalid");
    expect(safeProofUrl("", "link").kind).toBe("invalid");
  });

  it("does not treat a data url as an image for a link proof", () => {
    expect(safeProofUrl("data:image/png;base64,iVBORw0KGgo=", "link").kind).toBe("invalid");
  });
});
