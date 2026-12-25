// What was read of one row of a document's tree, and what an editor does about it (plan M3b H1; RowInterpretation.vue):
// a statement's decompositions and links, or the links of a node's title, in one shape; reviewed, or linked to a
// concept chosen, and read again after. A row changed meanwhile is read again too, and what was asked for not done:
// the editor decides on what they see now.
import type { Ref } from "vue";

import {
  ApiError,
  getNodeInterpretation,
  getStatementInterpretation,
  linkConcept,
  proposeConcept,
  reviewInterpretation,
  type ConceptHit,
  type ConceptLink,
  type Decomposition,
  type InterpretationItem,
  type LinkHolder,
} from "@/api";
import { isolate } from "@/bidi";
import { isMerged, labelFailure, linkFailure, linkInTheWay, namedConcepts } from "@/conceptByLabel";
import { codeOf } from "@/conceptRefusals";
import type { Row } from "@/documentTree";
import { t } from "@/i18n/de";
import { conceptName, decidedOn, quoted, type ConceptNamed } from "@/interpretationWords";
import { failureNotice, type Notice } from "@/notice";
import { statusIri, statusOf, statusWord, type ReviewStatus } from "@/reviewStatus";

/** What was read of a row, a statement's or a node's. */
export interface RowReading {
  decompositions: Decomposition[];
  /** Of the row itself. */
  links: ConceptLink[];
  labels: Record<string, string>;
}

/** How a choice went: the link that stands for it now, and what went wrong, both where only a part of it was done. */
export interface Linked {
  link?: string;
  problem?: Notice;
  /** Those a label proposed may mean, where it was refused for them. */
  named?: ConceptHit[];
}

/** What the parts of the section may do; each says how it went, a failure is the asker's to show. */
export interface RowActs {
  /** Sets the status of a decomposition or a link, named `what`; why it failed, or null. */
  review: (item: InterpretationItem, status: ReviewStatus, what: string) => Promise<Notice | null>;
  /** Confirms all that is named, or none of it; why it failed, or null. */
  confirmAll: (items: InterpretationItem[]) => Promise<Notice | null>;
  /** Links the holder to the concept, in place of `replaced`; `there`: its link to that concept already. */
  link: (holder: LinkHolder, hit: ConceptHit, links: { replaced?: ConceptLink; there?: ConceptLink }) => Promise<Linked>;
  /**
   * Links the holder to the content `label` names, a new proposal where there is none, in place of `replaced`; `links`:
   * those the holder has, one of which may be to that concept already.
   */
  propose: (holder: LinkHolder, label: string, links: { replaced?: ConceptLink; links?: readonly ConceptLink[] }) => Promise<Linked>;
}

/** The refusals that say the row stands otherwise than it was read. */
const CHANGED: ReadonlySet<string> = new Set(["stale_revision", "no_link", "holder_unfit"]);

export async function readRow(documentId: string, row: Row): Promise<RowReading> {
  if (row.kind === "statement") return getStatementInterpretation(documentId, row.statement.id);
  const { links } = await getNodeInterpretation(documentId, row.node.id);
  return { decompositions: [], links, labels: {} };
}

/**
 * What was read of the row and is proposed still, of the wording there is now, at the revisions shown; what an outdated
 * or a rejected decomposition is linked to is not to review, nor is a link to a concept the editors rejected: it takes
 * another one (backend app/db/interpretation_status.py).
 */
export function openItems(read: RowReading | null): InterpretationItem[] {
  if (!read) return [];
  const current = ({ applies, stale }: ConceptLink | Decomposition) => applies && !stale;
  const open = (kind: InterpretationItem["kind"], rows: (ConceptLink | Decomposition)[]): InterpretationItem[] =>
    rows
      .filter((row) => current(row) && statusOf(row.review_status) === "proposed")
      .map(({ id, revision }) => ({ kind, id, revision }));
  const standing = read.decompositions.filter((one) => current(one) && statusOf(one.review_status) !== "rejected");
  const openLinks = (links: ConceptLink[]) => open("concept_link", links.filter(({ concept }) => concept.state !== "rejected"));
  return [...standing.flatMap((one) => [...open("decomposition", [one]), ...openLinks(one.links)]), ...openLinks(read.links)];
}

/** The link `id` in what was read of the row, the row's own or a decomposition's. */
export function linkIn(read: RowReading | null, id: string): ConceptLink | undefined {
  return [...(read?.links ?? []), ...(read?.decompositions ?? []).flatMap(({ links }) => links)].find((link) => link.id === id);
}

interface Section {
  /** Reads the row again. */
  load: () => Promise<void>;
  /** Tells how an act went once the page shows it. */
  say: (words: string) => void;
  /** The link `id` as it was read last. */
  linked: (id: string) => ConceptLink | undefined;
  /**
   * Takes the keyboard, where what it rested on went, to the section's heading, or `onward`, to the way on, and tells
   * whether it did.
   */
  settle: (onward?: boolean) => Promise<boolean>;
  /** Tells what went wrong with `what` where the section went meanwhile, and whether it did. */
  late: (what: string, problem: string) => boolean;
}

/** The acts of a row's section, each telling how it went. */
export function rowActs(documentId: Ref<string>, { load, say, linked, settle, late }: Section): RowActs {
  const isChanged = (error: unknown) => error instanceof ApiError && !!error.code && CHANGED.has(error.code);
  const seen = ({ id, revision }: ConceptLink) => ({ id, revision });

  /** What went wrong, told as `problem`, elsewhere where the section is gone; a row changed meanwhile is read again. */
  async function failed(
    error: unknown,
    problem: Notice,
    what: string,
    changed = isChanged(error),
  ): Promise<{ changed: boolean; problem: Notice }> {
    const line = changed ? t("interpretation.row.changedLate") : [problem.text, problem.explanation].filter(Boolean).join(" ");
    if (!late(what, line) && changed) await load();
    return { changed, problem: changed ? { text: t("interpretation.row.changed"), failed: true } : problem };
  }

  function turnDown(link: ConceptLink): Promise<unknown> {
    return reviewInterpretation(documentId.value, "rejected", [{ kind: "concept_link", ...seen(link) }]);
  }

  /** Sets the status of `items`, all or none, then says `words`; what failed is told of `what`. */
  async function set(items: InterpretationItem[], status: ReviewStatus, what: string, words: string, onward = false): Promise<Notice | null> {
    try {
      await reviewInterpretation(documentId.value, status, items);
    } catch (error) {
      const { changed, problem } = await failed(error, failureNotice(error, t("interpretation.row.reviewFailed")), what);
      if (!changed) return problem;
      say(problem.text);
      await settle();
      return null;
    }
    await load();
    say(words);
    await settle(onward);
    return null;
  }

  /** Links the holder to `concept`, in place of `replaced`; `there`: its link to it already; `label`: typed for it. */
  async function link(
    holder: LinkHolder,
    concept: ConceptNamed & { id: string },
    { replaced, there }: { replaced?: ConceptLink; there?: ConceptLink },
    label?: string,
  ): Promise<Linked> {
    const name = isolate(conceptName(concept));
    const was = replaced && replaced.id !== there?.id && isolate(conceptName(replaced.concept));
    // a link a person decided on is only replaced as itself: the other one is turned down by an act of its own
    const apart = replaced && there && there.id !== replaced.id && decidedOn(there) ? { replaced, there } : null;
    const stands = apart && !there?.stale && statusOf(apart.there.review_status) === "confirmed";
    let link = there?.id ?? "";
    try {
      if (stands) {
        await turnDown(apart.replaced);
      } else {
        const instead = apart?.there ?? replaced ?? there;
        ({ id: link } = await linkConcept(documentId.value, holder, concept.id, instead ? seen(instead) : null));
      }
    } catch (error) {
      const why = label === undefined ? linkFailure(error, conceptName(concept)) : labelFailure(error, label);
      const moved = isChanged(error) || (label !== undefined && isMerged(error));
      const { changed, problem } = await failed(error, why, quoted(conceptName(concept)), moved);
      // what is asked for is no longer to be had here: the picker went, and its problem with it
      if (changed && (await settle())) say(problem.text);
      return { problem };
    }
    if (apart && !stands && statusOf(apart.replaced.review_status) !== "rejected") {
      try {
        await turnDown(apart.replaced);
      } catch {
        const words = t("interpretation.concepts.halfDone", { name, was: was || "" });
        if (!late(quoted(conceptName(concept)), words)) await load();
        return { link, problem: { text: words, failed: true } };
      }
    }
    await load();
    say(was ? t("interpretation.concepts.chosenInstead", { name, was }) : t("interpretation.concepts.chosen", { name }));
    return { link };
  }

  /** That the link `id` stands now, by the concept it is to: the one there was or a new one, as it was read again. */
  function linkedWords(id: string, label: string, replaced?: ConceptLink): string {
    const concept = linked(id)?.concept;
    if (!concept) return t("interpretation.concepts.linkedUnread", { label: isolate(label) });
    const name = isolate(conceptName(concept));
    const was = replaced && replaced.id !== id && isolate(conceptName(replaced.concept));
    const words = [was ? t("interpretation.concepts.linkedInstead", { name, was }) : t("interpretation.concepts.linked", { name })];
    if (concept.state === "confirmed") words.push(t("interpretation.concepts.asConfirmed"));
    if (concept.state === "proposed") words.push(t("interpretation.concepts.asProposal"));
    return words.join(" ");
  }

  async function propose(
    holder: LinkHolder,
    label: string,
    { replaced, links = [] }: { replaced?: ConceptLink; links?: readonly ConceptLink[] },
  ): Promise<Linked> {
    let id = "";
    try {
      ({ id } = await proposeConcept(documentId.value, holder, label, replaced ? seen(replaced) : null));
    } catch (error) {
      const there = linkInTheWay(error, links);
      if (there) return link(holder, there.concept, { replaced, there }, label);
      const named = codeOf(error) === "label_taken" ? await namedConcepts(error) : undefined;
      const { changed, problem } = await failed(error, labelFailure(error, label), quoted(label));
      if (changed && (await settle())) say(problem.text);
      return { problem, named };
    }
    await load();
    say(linkedWords(id, label, replaced));
    return { link: id };
  }

  return {
    review: (item, status, what) =>
      set([item], status, what, t("interpretation.row.reviewed", { what, status: statusWord(statusIri(status)) })),
    confirmAll: (items) =>
      set(items, "confirmed", t("interpretation.row.all"), t("interpretation.row.confirmedAll", { count: items.length }), true),
    link,
    propose,
  };
}
