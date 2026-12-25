// What Wikipedia says of an entry (plan M3d B4; ArticleIntroduction.vue, PickerIntroductions.vue): where its authors
// are named, and the few words of it that tell one entry of a list from another.
import type { Introduction } from "@/api";

/** The most signs of a short one, the sign for what is left out among them. */
export const SHORT_SIGNS = 120;
const LEFT_OUT = " …";

/** The text's beginning, up to the end of a word; whole where it is short, and then as the server ended it. */
export function shortIntroduction(text: string): string {
  const signs = [...text];
  if (signs.length <= SHORT_SIGNS) return text;
  // one more: a word may end just there
  const head = signs.slice(0, SHORT_SIGNS - LEFT_OUT.length + 1).join("");
  const end = head.lastIndexOf(" ");
  const kept = end > 0 ? head.slice(0, end) : signs.slice(0, SHORT_SIGNS - LEFT_OUT.length).join("");
  return kept.replace(/[\s,;:–(-]+$/, "") + LEFT_OUT;
}

/** The article's history: it names its authors, as the licence asks. */
export function authorsAddress({ url }: Introduction): string {
  const address = new URL(url);
  address.searchParams.set("action", "history");
  return address.href;
}
