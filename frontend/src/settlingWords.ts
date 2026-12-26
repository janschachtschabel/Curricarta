// The editors' list, "Freigabe in Reihe", in words (plan M4 A2; SettlingRow.vue and the questions about its rows).
import type { DocumentFacets, SettlingMissing, SettlingRow } from "@/api";
import { isolate } from "@/bidi";
import { gradesText } from "@/documentFacets";
import { elsewhereText, workWords } from "@/documentMeta";
import { LOCALE, messages, t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";
import { word } from "@/registerWords";
import type { ChangedPart } from "@/settlingChanges";
import { doubtsOf, unsureOf, type Doubt } from "@/settlingChoice";
import type { RowNote } from "@/settlingChosen";
import type { WorkChoice } from "@/settlingDraft";
import type { Twin } from "@/settlingTwins";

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

function gradesInLine({ grades }: DocumentFacets): string {
  if (!grades) return "";
  const { grade_from: from, grade_to: to } = grades;
  return from === 0 ? gradesText(grades) : t("facets.inLine", { count: to - from + 1, grades: gradesText(grades) });
}

/** What a curriculum is counted by. */
export function facetText(facet: DocumentFacets): string {
  const grades = gradesInLine(facet);
  const words = [
    facet.subject ? word(messages.facets.subjects, facet.subject) : "",
    grades,
    ...facet.school_forms.map((form) => word(messages.facets.schoolForms, form)),
    ...(grades ? [] : facet.stages.map((stage) => word(messages.facets.stages, stage))),
  ].filter(Boolean);
  return words.length ? listed(words) : t("settling.row.noFacets");
}

/** The first of them by their titles, and how many more. */
export function namesOf(rows: { title: string | null }[]): string {
  return firstOf(rows.map(spokenTitle));
}

function firstOf(names: string[]): string {
  const titles = listed(names.slice(0, NAMED));
  const count = names.length - NAMED;
  return count > 0 ? t("settling.andOthers", { titles, count }) : titles;
}

/** With their places in the list: two readings of one document mostly have the same title. */
const placed = (others: Twin[]): string =>
  firstOf(others.map((one) => (one.at ? t("settling.placed", { title: spokenTitle(one), place: one.at.place, group: messages.settling.groups[one.at.state] }) : spokenTitle(one))));

/** The work that would fit is named where one is proposed: it is set on the document's page. */
export function atOddsText({ regions, work, proposal }: SettlingRow): string {
  const fitting = proposal?.work;
  const said = elsewhereText(regions, work, "list");
  return fitting ? `${said} ${t("settling.atOddsFits", { work: isolate(workWords({ ...fitting, id: fitting.id ?? "", iri: null })) })}` : said;
}

const DOUBTS: Record<Doubt, (row: SettlingRow, work?: WorkChoice) => string[]> = {
  at_odds: (row) => [atOddsText(row)],
  disagrees: ({ disagrees }) => [t("settling.doubts.disagrees", { facts: listed(disagrees.map((fact) => messages.facets.facts[fact])) })],
  unsure: (row, work) =>
    unsureOf(row, work).map((why) => messages.settling.unsure[why === "similar" && !row.proposal?.similar_works.length ? "similar_draft" : why]),
  same_work: ({ proposal }) => {
    const titles = namesOf(proposal?.same_work ?? []);
    return [proposal?.work ? t("settling.doubts.sameWork", { titles }) : t("settling.doubts.maybeSame", { titles })];
  },
  check_failed: ({ check_failed }) => [check_failed === "cancelled" ? t("settling.doubts.check_cancelled") : `${t("settling.doubts.check_failed")} ${jobFailureText(check_failed)}`],
  withdrawn: ({ withdrawn_at }) => [t("settling.doubts.withdrawn", { date: dateFormat.format(new Date(withdrawn_at ?? "")) })],
  later: ({ later_revision }) => [t("settling.doubts.later", { revision: later_revision ?? 0 })],
  editions: (row) => [editionsText(row)],
};

/** Which editions of its work would count beside it, and how one takes the other's place: a frozen one's this row can. */
function editionsText({ other_editions }: SettlingRow): string {
  const others = other_editions ?? [];
  const editions = firstOf(others.map((one) => isolate(one.edition ? t("settling.doubts.edition", { title: titleOf(one), edition: one.edition }) : titleOf(one))));
  const ways = [
    others.some(({ frozen }) => frozen) ? t("settling.doubts.editionsFrozen") : "",
    others.some(({ frozen }) => !frozen) ? t("settling.doubts.editionsOpen") : "",
  ];
  return [t("settling.doubts.editions", { count: others.length, editions }), ...ways].filter(Boolean).join(" ");
}

/** What is to be looked at before the row is chosen, a sentence or two each. `work`: the one the editor wrote for it. */
export function doubtTexts(row: SettlingRow, work?: WorkChoice): string[] {
  return doubtsOf(row, work).flatMap((doubt) => DOUBTS[doubt](row, work));
}

/** What the page itself knows of a row, to be looked at as well. */
export function noteText(note: RowNote): string {
  switch (note.kind) {
    case "aside":
      return t("settling.notes.aside", { title: spokenTitle(note) });
    case "taken":
    case "twin":
      return t(`settling.notes.${note.kind}`, { titles: placed(note.others) });
    case "exists":
      return t("settling.notes.exists", { work: isolate(workWords({ ...note.work, id: note.work.id ?? "", iri: null })) });
    default:
      return t(`settling.notes.${note.kind}`);
  }
}
