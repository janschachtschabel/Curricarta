// A key a request that makes something is sent with (batchMaking.ts): by it the server knows the repeat of one whose
// answer was lost, the browser's own among them. crypto.randomUUID is there on https alone; inside a house the app may
// run on plain http.

/** A UUID of version 4, drawn anew. */
export function requestKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const digits = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return digits.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");
}
