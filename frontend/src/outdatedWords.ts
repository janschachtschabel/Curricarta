// Whether another took a curriculum's place, in words (plan M4; backend app/db/outdated.py): the same in the lists, in
// the search and at the top of its page. By what is published alone.
import type { CurrentDocument, Outdated } from "@/api";
import { t } from "@/i18n/de";

/** Each way it was replaced; none for one that counts. An API of the image before says nothing of it. */
export function outdatedTexts({ newer_revision, superseded }: Partial<Outdated>): string[] {
  return [newer_revision ? t("outdated.revision", { revision: newer_revision }) : "", superseded ? t("outdated.edition") : ""].filter(Boolean);
}

export function currentWords({ edition, revision }: CurrentDocument): string {
  const which = edition ? t("outdated.whichEdition", { edition, revision }) : t("outdated.whichRevision", { revision });
  return t("outdated.toCurrent", { which });
}
