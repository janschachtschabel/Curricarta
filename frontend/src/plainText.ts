// A text as the server takes it (backend app/core/auth.py, `shows_whole` and `visible_only`): it refuses one that holds
// signs which show nothing - a line break, a no-break space or a soft hyphen as they come with what is pasted from a
// PDF. Nobody can look for those, so they are taken out before it is sent: any space a plain one, a run of them one.
const SPACES = /[\t\n\v\f\r\u0085\p{Zs}\p{Zl}\p{Zp}]+/gu;
/** Control and format signs, half and unassigned ones, and what shows nothing without being of these. */
const HIDDEN = /[\p{Cc}\p{Cf}\p{Cs}\p{Cn}]/gu;
const INVISIBLE: readonly (readonly [from: number, to: number])[] = [
  [0x034f, 0x034f],
  [0x115f, 0x1160],
  [0x17b4, 0x17b5],
  [0x180b, 0x180f],
  [0x2800, 0x2800],
  [0x3164, 0x3164],
  [0xfe00, 0xfe0f],
  [0xffa0, 0xffa0],
  [0xe0100, 0xe01ef],
];

function shows(sign: string): boolean {
  const code = sign.codePointAt(0) ?? 0;
  return !INVISIBLE.some(([from, to]) => code >= from && code <= to);
}

export function plainText(value: string): string {
  // hidden signs first: one between two spaces, or between a letter and its accent, would leave them apart
  const shown = [...value.replace(SPACES, " ").replace(HIDDEN, "")].filter(shows).join("");
  return shown.normalize("NFC").replace(/ +/g, " ").trim();
}

/** How many signs the server counts in it: not what `length` does, which counts some twice. */
export function signsOf(value: string): number {
  return [...value].length;
}
