const DEFAULT_NEXT_PATH = "/dashboard";
const ENCODED_CONTROL_OR_BACKSLASH = /%(?:0[0-9a-f]|1[0-9a-f]|7f|5c)/i;

export function getSafeNextPath(candidate: string | null, fallback = DEFAULT_NEXT_PATH): string {
  if (
    !candidate
    || !candidate.startsWith("/")
    || candidate.startsWith("//")
    || candidate.includes("\\")
    || /[\u0000-\u001f\u007f]/.test(candidate)
    || ENCODED_CONTROL_OR_BACKSLASH.test(candidate)
  ) {
    return fallback;
  }

  try {
    const destination = new URL(candidate, "https://sturdy.invalid");
    if (destination.origin !== "https://sturdy.invalid") return fallback;
    const path = `${destination.pathname}${destination.search}${destination.hash}`;
    if (!path.startsWith("/") || path.startsWith("//") || path.includes("\\")) return fallback;
    return path;
  } catch {
    return fallback;
  }
}