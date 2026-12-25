// What others see of a published curriculum, by the rights of its entry (plan M4v A5, A7; backend app/db/access.py):
// said where it is published (DocumentPublication.vue) and where the rights are set (SourceRights.vue), in the same
// sentences - so the one who sets a status reads what the one who publishes will.
import type { Provenance, RightsStatus } from "@/api";
import { messages, t } from "@/i18n/de";
import { word } from "@/registerWords";

/** The rights that let others read the wording. */
const OPEN: ReadonlySet<string> = new Set<RightsStatus>(["amtlich", "offen_lizenziert"]);
/** What an account brought in is that account's; the register's own entries are nobody's. */
const BROUGHT: ReadonlySet<string> = new Set(["upload", "url"]);

type Whose = { provenance: Provenance; mine: boolean };

export function opensWording(rights: RightsStatus): boolean {
  return OPEN.has(rights);
}

/** Brought in by an account: open to others by a published curriculum alone. */
export function isBrought(entry: Pick<Whose, "provenance">): boolean {
  return BROUGHT.has(entry.provenance);
}

/** Brought in by the account itself. */
export function isOwn(entry: Whose): boolean {
  return entry.mine && isBrought(entry);
}

/** Brought in by another account: only that one publishes what is made of it. */
export function isAnothers(entry: Whose): boolean {
  return !entry.mine && isBrought(entry);
}

/** What others see of a curriculum made of the entry once it is published, with these rights: a sentence each. */
export function seenBy(entry: Whose, rights: RightsStatus): string[] {
  const open = opensWording(rights);
  const file = isOwn(entry) ? "seenOwnFile" : "seenFile";
  return [
    t(`documents.page.publication.${open ? "seenWhole" : "seenOutline"}`, { rights: word(messages.sources.rights, rights) }),
    t("documents.page.publication.seenContent"),
    t("documents.page.publication.seenInterpretation"),
    ...(open ? [t(`documents.page.publication.${file}`)] : []),
  ];
}
