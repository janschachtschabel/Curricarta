// The editors' list, "Freigabe in Reihe", in words (plan M4 A2; SettlingRow.vue and the questions about its rows).
import type { SettlingFacets, SettlingMissing, SettlingRow } from "@/api";
import { isolate } from "@/bidi";
import { LOCALE, messages, t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";
import { word } from "@/registerWords";
import type { ChangedPart } from "@/settlingChanges";
import { doubtsOf, type Doubt } from "@/settlingChoice";

const dateFormat = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium" });
/** So many of the others are named. */
const NAMED = 3;

export function titleOf({ title }: { title: string | null }): string {
  return title ?? t("settling.untitled");
}

/** Where it stands within a sentence. */
export const spokenTitle = (row: { title: string | null }): string => isolate(titleOf(row));

const listed = (words: string[]): string => words.join(", ");

export const missingText = (missing: readonly SettlingMissing[]): string =>
  t("settling.missingLine", { parts: listed(missing.map((part) => messages.settling.missing[part])) });

export const movedText = (parts: readonly ChangedPart[]): string =>
  t("settling.row.moved", { parts: listed(parts.map((part) => messages.settling.parts[part])) });

function gradesText({ grades }: SettlingFacets): string {
  if (!grades) return "";
  const { grade_from: from, grade_to: to } = grades;
  return from === to ? t("settling.facets.oneGrade", { from }) : t("settling.facets.grades", { from, to });
}

/** What a curriculum is counted by. */
export function facetText(facet: SettlingFacets): string {
  const grades = gradesText(facet);
  const words = [
    facet.subject ? word(messages.settling.subjects, facet.subject) : "",
    grades,
    ...facet.school_forms.map((form) => word(messages.settling.schoolForms, form)),
    ...(grades ? [] : facet.stages.map((stage) => word(messages.settling.stages, stage))),
  ].filter(Boolean);
  return words.length ? listed(words) : t("settling.row.noFacets");
}

function sameWorkText(same: { title: string | null }[]): string {
  const titles = listed(same.slice(0, NAMED).map(spokenTitle));
  const count = same.length - NAMED;
  return count > 0 ? t("settling.doubts.sameWorkMore", { titles, count }) : t("settling.doubts.sameWork", { titles });
}

const DOUBTS: Record<Doubt, (row: SettlingRow) => string[]> = {
  disagrees: ({ disagrees }) => [t("settling.doubts.disagrees", { facts: listed(disagrees.map((fact) => messages.settling.facts[fact])) })],
  unsure: ({ proposal }) => (proposal?.unsure ?? []).map((why) => messages.settling.unsure[why]),
  same_work: ({ proposal }) => [sameWorkText(proposal?.same_work ?? [])],
  check_failed: ({ check_failed }) => [check_failed === "cancelled" ? t("settling.doubts.check_cancelled") : `${t("settling.doubts.check_failed")} ${jobFailureText(check_failed)}`],
  withdrawn: ({ withdrawn_at }) => [t("settling.doubts.withdrawn", { date: dateFormat.format(new Date(withdrawn_at ?? "")) })],
  later: ({ later_revision }) => [t("settling.doubts.later", { revision: later_revision ?? 0 })],
};

/** What is to be looked at before the row is chosen, a sentence or two each. */
export function doubtTexts(row: SettlingRow): string[] {
  return doubtsOf(row).flatMap((doubt) => DOUBTS[doubt](row));
}
