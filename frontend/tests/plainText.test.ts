import { describe, expect, it } from "vitest";

import { plainText } from "@/plainText";

// the counterpart of backend app/core/auth.py: shows_whole refuses what this takes out
describe("a text as the server takes it", () => {
  it.each([
    ["a line break, a tab and a run of spaces", "a\r\n b\t\tc", "a b c"],
    ["unusual spaces", "a\u00a0b\u202fc\u3000d\u2028e\u0085f", "a b c d e f"],
    ["signs that show nothing", "a\u00adb\u200bc\u2060d\ufeffe\u034ff\u2800g\ufe0fh\u{e0100}i\u0000j", "abcdefghij"],
    ["half a sign", "a\ud800b", "ab"],
    ["two spellings", "a\u0308 \ufb01", "\u00e4 \ufb01"],
    ["what composes once a hidden sign is gone", "a\u034f\u0308", "\u00e4"],
    ["what shows whole", "§ 5 Abs. 1 – „so“ 😀 ß", "§ 5 Abs. 1 – „so“ 😀 ß"],
    ["nothing that shows", " \u200b\n", ""],
  ])("takes %s", (_what, given, plain) => {
    expect(plainText(given)).toBe(plain);
    expect(plainText(plain)).toBe(plain);
  });
});
