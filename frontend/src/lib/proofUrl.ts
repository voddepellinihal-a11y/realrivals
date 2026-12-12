export type SafeProof =
  | { kind: "image"; url: string }
  | { kind: "link"; url: string }
  | { kind: "invalid"; url: string };

const IMAGE_DATA_URL =
  /^data:image\/(png|jpeg|jpg|gif|webp);base64,[A-Za-z0-9+/=\s]+$/i;

/**
 * Reject anything that is not an http(s) link or a supported base64 image.
 * React 18 only warns about `javascript:` hrefs, so this check must happen
 * before the value reaches an `<a href>` or `<img src>`.
 */
export function safeProofUrl(value: string | null | undefined, proofType: string): SafeProof {
  if (typeof value !== "string" || !value.trim()) return { kind: "invalid", url: "" };
  const url = value.trim();

  if (proofType === "photo" && IMAGE_DATA_URL.test(url)) {
    return { kind: "image", url };
  }
  try {
    const parsed = new URL(url);
    if ((parsed.protocol === "http:" || parsed.protocol === "https:") && parsed.hostname) {
      return { kind: "link", url };
    }
  } catch {
    // malformed URLs fall through to "invalid"
  }
  return { kind: "invalid", url };
}
