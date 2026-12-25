// The editors' decisions on alignments (plan M3c D4, M3d A2; AlignmentReviewView.vue, ConceptAlignmentEditor.vue): each
// sent at the revisions the page shows, kept for this visit with what takes it back, and said. What another changed
// meanwhile is read again before the refusal is told, what was chosen left as it is. A verdict whose answer was lost is
// looked up at the concept before anything is told (conceptRefusals.ts); setting an entry and closing a case may simply
// be sent once more.
import { computed, reactive, ref } from "vue";

import {
  closeAlignmentCase,
  getConceptAlignments,
  reviewAlignment,
  setAlignment,
  type Alignment,
  type AlignmentSystem,
  type AlignmentVerdict,
  type AtRevision,
  type AuthorityEntry,
  type ReviewStatus,
} from "@/api";
import { notEditor, type AlignmentList } from "@/alignmentList";
import { isOutdated, isMeanwhile, NoAnswer, repeatable, rivalOf, type AlignmentRefused } from "@/alignmentRefusals";
import { isEmptied, keyOf, type AlignmentRow } from "@/alignmentRows";
import { EXACT, entryAddress, entryIri } from "@/alignmentWords";
import { isolate } from "@/bidi";
import { UnknownOutcome, codeOf, refusedBy, seen, useSending, type Refused } from "@/conceptRefusals";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { conceptName } from "@/interpretationWords";
import { sayAnew } from "@/liveRegion";
import { statusIri, statusOf } from "@/reviewStatus";

/** What a decision is taken back by. */
interface WayBack {
  alignment: AtRevision;
  /** What it was before. */
  status: ReviewStatus;
  concept: AtRevision;
  /** With a link that stood before with another relation: that one. */
  relation?: string;
}

export interface AlignmentDecision {
  id: number;
  kind: "confirmed" | "set" | "rejected" | "closed";
  name: string;
  system: AlignmentSystem;
  /** The entry's label; none of a case closed. */
  target: string | null;
  /** What the entry became to the concept, where that was changed with it. */
  relation: string | null;
  /** None where nothing takes it back, or it was. */
  back: WayBack | null;
  /** Taken back; or not to be any more: changed elsewhere, or decided on again here. */
  undone: "undone" | "elsewhere" | "overtaken" | null;
  busy: boolean;
  problem: Refused | null;
}

/** Where the page tells of a decision; the keyboard goes there where its row is not shown. */
export const decisionId = ({ id }: AlignmentDecision): string => `alignment-decision-${id}`;

const isConfirmed = ({ review_status }: Alignment) => statusOf(review_status) === "confirmed";
const isTo = ({ system, target }: Alignment, entry: AuthorityEntry) =>
  entryAddress(system, target.iri) === entryAddress(system, entryIri(system, entry.id));

/** Whether a confirmed exact link stands in the way of `entry` as another one: the server takes one of a system. */
const standsInWay = (alignment: Alignment, entry: AuthorityEntry) =>
  isConfirmed(alignment) && alignment.relation === EXACT && !isTo(alignment, entry);

/** Of all pages of this visit: a decision taken back late leads to none of the page after. */
let serial = 0;

/** What the decisions need of the rows they are made in. */
export type DecisionList = Pick<AlignmentList, "items" | "reload" | "remove" | "hold" | "has" | "shut" | "focusOn">;

/** `recount`: what there is to do changed. */
export function useAlignmentDecisions(list: DecisionList, recount: () => void) {
  const decisions = ref<AlignmentDecision[]>([]);
  /** What was done last, read out and shown, and the decision it is of. */
  const said = ref("");
  const saidOf = ref<number | null>(null);
  /** It is of two decisions, each with its own way back. */
  const paired = ref(false);
  const send = useSending();

  function say(message: string, decision: number | null = null): void {
    said.value = sayAnew(said.value, message);
    saidOf.value = decision;
    paired.value = false;
  }

  /** The decision last said, while it can be taken back. */
  const revocable = computed(() => decisions.value.find(({ id, back }) => id === saidOf.value && back) ?? null);

  function refuse(error: unknown, failed: string, act: (lookOnly: boolean) => Promise<void>, item: AlignmentRow): AlignmentRefused {
    const refused: AlignmentRefused = { ...refusedBy(error, failed), rival: rivalOf(error, item) };
    if (error instanceof NoAnswer) refused.notice = { text: t("alignments.failed.noAnswer"), failed: true };
    if (error instanceof UnknownOutcome) refused.again = () => attempt(failed, item, act, true);
    if (notEditor(error)) list.shut();
    return refused;
  }

  /** Does `act`; what it was refused by, the list read again where that says it is old. */
  async function attempt(
    failed: string,
    item: AlignmentRow,
    act: (lookOnly: boolean) => Promise<void>,
    lookOnly = false,
  ): Promise<AlignmentRefused | null> {
    try {
      await act(lookOnly);
      return null;
    } catch (error) {
      const refused = refuse(error, failed, act, item);
      if (!isOutdated(error, item)) return refused;
      recount();
      if (!(await list.reload())) return refused;
      if (isMeanwhile(error, item)) refused.notice = { text: t("conceptReview.failed.meanwhile"), failed: true };
      if (!list.has(keyOf(item))) say(t("alignments.said.gone", { name: nameOf(item) }));
      return refused;
    }
  }

  const nameOf = (item: AlignmentRow) => isolate(conceptName(item.concept));

  function keep(
    kind: AlignmentDecision["kind"], item: AlignmentRow, target: string | null, back: WayBack | null, relation: string | null = null,
  ): number {
    const id = ++serial;
    const { system, concept } = item;
    decisions.value.unshift(
      reactive({ id, kind, name: conceptName(concept), system, target, relation, back, undone: null, busy: false, problem: null }),
    );
    return id;
  }

  /** What was decided on the alignment before it came to stand as `now` can be taken back no more: the server takes no old revision. */
  function overtake(now: AtRevision): void {
    for (const decision of decisions.value) {
      if (decision.back?.alignment.id !== now.id || decision.back.alignment.revision >= now.revision) continue;
      decision.back = decision.problem = null;
      decision.undone = "overtaken";
    }
  }

  /** The row goes, and what is left is read again behind the reader. */
  async function done(item: AlignmentRow, gone: boolean): Promise<void> {
    if (gone) await list.remove(keyOf(item));
    void list.reload();
    recount();
  }

  /**
   * Sends a verdict. An answer lost, the concept tells whether it took effect: a rejected alignment it names no more,
   * any other with its status.
   */
  function judge(id: string, verdict: AlignmentVerdict, concept: string, lookOnly: boolean): Promise<AtRevision> {
    const look = async (): Promise<AtRevision | null> => {
      const now = (await getConceptAlignments(concept)).alignments.find((one) => one.id === id);
      if (!now) return verdict.status === "rejected" ? { id, revision: verdict.revision + 1 } : null;
      const { relation = now.relation } = verdict;
      const stands = now.review_status === statusIri(verdict.status) && now.relation === relation && now.revision > verdict.revision;
      return stands ? seen(now) : null;
    };
    return send(`${verdict.status} ${id}`, () => reviewAlignment(id, verdict), look, lookOnly);
  }

  /** Judges as a decision of its own, not as the way back of one. */
  async function decide(id: string, verdict: AlignmentVerdict, concept: string, lookOnly: boolean): Promise<AtRevision> {
    const now = await judge(id, verdict, concept, lookOnly);
    overtake(now);
    return now;
  }

  /** Gives a confirmed link another relation, as it is shown: refused where another changed it meanwhile. */
  const relateTo = ({ id, revision }: Alignment, relation: string, concept: AtRevision, lookOnly: boolean) =>
    decide(id, { status: "confirmed", revision, concept, relation }, concept.id, lookOnly);

  /** `relation`: the one chosen. The one it has is not named, so that the proposal stays whose it is. */
  function confirm(item: AlignmentRow, alignment: Alignment, relation: string): Promise<AlignmentRefused | null> {
    const concept = seen(item.concept);
    const chosen = relation === alignment.relation ? {} : { relation };
    return attempt(t("alignments.failed.confirm"), item, async (lookOnly) => {
      const verdict: AlignmentVerdict = { status: "confirmed", revision: alignment.revision, concept, ...chosen };
      const now = await decide(alignment.id, verdict, concept.id, lookOnly);
      const { label } = alignment.target;
      const id = keep("confirmed", item, label, { alignment: now, status: "proposed", concept }, chosen.relation);
      say(t("alignments.said.linked", { name: nameOf(item), target: isolate(label) }), id);
      await done(item, true);
    });
  }

  /** The relation of the row's own confirmed link, changed there. */
  function relate(item: AlignmentRow, alignment: Alignment, relation: string): Promise<AlignmentRefused | null> {
    const concept = seen(item.concept);
    return attempt(t("alignments.failed.relation"), item, async (lookOnly) => {
      const now = await relateTo(alignment, relation, concept, lookOnly);
      const { label } = alignment.target;
      const id = keep("set", item, label, wayBack(now, alignment, relation, concept), relation);
      say(t("alignments.said.relationSet", { name: nameOf(item), target: isolate(label) }), id);
      await done(item, true);
    });
  }

  /** What rejects an alignment read at the concept `at`, and keeps it: its place among the decisions. */
  async function turnDown(item: AlignmentRow, alignment: Alignment, at: string, lookOnly: boolean): Promise<number> {
    const now = await decide(alignment.id, { status: "rejected", revision: alignment.revision }, at, lookOnly);
    const status = statusOf(alignment.review_status) ?? "proposed";
    // confirmed again, it is at the concept shown: the one it was read at may be merged into that
    return keep("rejected", item, alignment.target.label, { alignment: now, status, concept: seen(item.concept) });
  }

  /** Rejects the row's alignment, or one that stands in its way, read at the concept `at`. */
  function reject(item: AlignmentRow, alignment: Alignment, at = item.concept.id): Promise<AlignmentRefused | null> {
    return attempt(t("alignments.failed.reject"), item, async (lookOnly) => {
      const id = await turnDown(item, alignment, at, lookOnly);
      say(t("alignments.said.rejected", { name: nameOf(item), target: isolate(alignment.target.label) }), id);
      await done(item, alignment.id === item.alignment?.id);
    });
  }

  /**
   * The row's own link, rejected as the first of two decisions: it stands in the way of another exact one. The row
   * stays, with the entry chosen in it, until that is set or the link is back.
   */
  async function clearWay(item: AlignmentRow, alignment: Alignment, lookOnly: boolean) {
    const rejected = await turnDown(item, alignment, item.concept.id, lookOnly);
    const row = { ...item, alignment: { ...alignment, review_status: statusIri("rejected") } };
    list.hold(row);
    return { rejected, row };
  }

  /** The new link was not set and the old one is gone: says so, and brings the row up to date where it was old. */
  async function stillEmpty(row: AlignmentRow, error: unknown, rejected: number | null): Promise<void> {
    if (rejected !== null && row.alignment) {
      const words = { name: nameOf(row), target: isolate(row.alignment.target.label) };
      const unknown = error instanceof NoAnswer || error instanceof UnknownOutcome;
      say(t(unknown ? "alignments.said.rejected" : "alignments.said.rejectedAlone", words), rejected);
    }
    if (isOutdated(error, row)) {
      const now = await getConceptAlignments(row.concept.id).catch(() => null); // unread, the row stays as it is
      if (now) {
        const { id, revision, concept_class, label, qualifier, definition } = now;
        list.hold({ ...row, concept: { id, revision, concept_class, label, qualifier, definition } });
        // the rejection is taken back at the concept as the row shows it now, else that is refused as old
        for (const { kind, back } of decisions.value) {
          if (kind === "rejected" && back?.alignment.id === row.alignment?.id && back) back.concept = seen(now);
        }
      }
    } else if (rejected !== null) {
      recount();
      void list.reload();
    }
  }

  /**
   * What is said of a new link and of the `other` it was to replace, whose rejection did not come through: as the row
   * `key` stands now. None: it could not be read, and nothing is concluded.
   */
  function besides(key: string | null, unsure: boolean, words: { name: string; target: string; other: string }): string {
    const unknown = unsure ? t("alignments.said.linkedUnsure", words) : null;
    if (key === null) return unknown ?? t("alignments.said.linkedRefused", words);
    const now = list.items.value?.find((row) => keyOf(row) === key);
    // the review list does not name what was decided on, however that was
    if (!now?.alignment) return unknown ?? t("alignments.said.linked", words);
    if (isEmptied(now)) return t("alignments.said.linkedGone", words);
    return t(isConfirmed(now.alignment) ? "alignments.said.linkedBoth" : "alignments.said.linkedBeside", words);
  }

  /**
   * What takes a link set by hand back: to the relation it had as `link`, else to a proposal. None where it stood so
   * already. Another's change in between, told by the revision, was not seen here: that is not confirmed again.
   */
  function wayBack(alignment: AtRevision, link: Alignment | null, relation: string, concept: AtRevision): WayBack | null {
    if (link?.id !== alignment.id || alignment.revision > link.revision + 1) return { alignment, status: "proposed", concept };
    return link.relation === relation ? null : { alignment, status: "confirmed", concept, relation: link.relation };
  }

  /**
   * Links an entry chosen by hand. The row's own, where that is another, is rejected with it: "this one, not that". The
   * two are decisions of their own, each taken back by itself. The link comes first, so that it stands where the
   * rejection does not go through, and what waits on is said; only an exact link in the way of another goes before it.
   * Where the entry is linked already and only the relation changes, that is a verdict on the link as it is shown:
   * refused where another changed it meanwhile, so that taking it back restores nothing the reader has not seen.
   */
  function set(item: AlignmentRow, entry: AuthorityEntry, relation: string): Promise<AlignmentRefused | null> {
    const { concept, system, alignment } = item;
    const before = list.items.value?.find(
      (one) => one.concept.id === concept.id && one.system === system && one.alignment && !isEmptied(one) && isTo(one.alignment, entry),
    )?.alignment;
    const link = before && isConfirmed(before) ? before : null;
    const changed = before ? before.relation !== relation : false;
    // what is done already where the answer to one of the two was lost, and is looked for
    let row = item;
    let rejected: number | null = null;
    let sent = false;
    return attempt(t("alignments.failed.set"), item, async (lookOnly) => {
      if (rejected === null && alignment && relation === EXACT && standsInWay(alignment, entry)) {
        ({ rejected, row } = await clearWay(item, alignment, lookOnly));
      }
      let made: AtRevision;
      try {
        if (link && changed) {
          const again = lookOnly && sent;
          sent = true;
          made = await relateTo(link, relation, seen(concept), again);
        } else {
          made = await repeatable(setAlignment(concept.id, { system, entry_id: entry.id, relation, revision: concept.revision }));
          overtake(made);
        }
      } catch (error) {
        if (isEmptied(row)) await stillEmpty(row, error, rejected);
        throw error;
      }
      const id = keep("set", item, entry.label, wayBack(made, link, relation, seen(concept)), changed ? relation : null);
      const words = { name: nameOf(item), target: isolate(entry.label) };
      if (!alignment || alignment.id === made.id || isEmptied(item)) {
        say(t(link && changed ? "alignments.said.relationSet" : "alignments.said.linked", words), id);
        return done(item, true);
      }
      const both = { ...words, other: isolate(alignment.target.label) };
      if (rejected === null) {
        try {
          await turnDown(item, alignment, concept.id, false);
        } catch (error) {
          if (notEditor(error)) list.shut();
          recount();
          // without the role the server names no proposals any more: that says nothing of this one
          const read = !notEditor(error) && (await list.reload());
          return say(besides(read ? keyOf(item) : null, error instanceof UnknownOutcome, both), id);
        }
      }
      // of no single decision: one button would not say which of the two it takes back
      say(t("alignments.said.linkedInstead", both));
      paired.value = true;
      await done(item, true);
    });
  }

  function close(item: AlignmentRow): Promise<AlignmentRefused | null> {
    const { concept, system } = item;
    return attempt(t("alignments.failed.close"), item, async () => {
      await repeatable(closeAlignmentCase(concept.id, { system, revision: concept.revision }));
      keep("closed", item, null, null);
      say(t("alignments.said.closed", { name: nameOf(item), system: t(`alignments.systems.${system}`) }));
      await done(item, true);
    });
  }

  /** Takes a decision back, the keyboard to its row where nothing holds it; one another changed since stays. */
  async function undo(decision: AlignmentDecision, lookOnly = false): Promise<void> {
    const { back } = decision;
    if (!back || decision.busy) return;
    decision.busy = true;
    decision.problem = null;
    const { id, revision } = back.alignment;
    const words = { name: isolate(decision.name), target: isolate(decision.target ?? "") };
    const verdict: AlignmentVerdict = { status: back.status, revision, ...(back.status === "confirmed" ? { concept: back.concept, relation: back.relation } : {}) };
    try {
      await judge(id, verdict, back.concept.id, lookOnly);
      decision.undone = "undone";
      if (decision.kind !== "set") say(t("alignments.said.undone", words));
      else say(t(back.status === "confirmed" ? "alignments.said.relationUndone" : "alignments.said.setUndone", words));
    } catch (error) {
      if (codeOf(error) === "stale_revision" || codeOf(error) === "no_alignment") {
        decision.undone = "elsewhere";
        say(t("alignments.said.notUndone", words));
      } else {
        decision.problem = refusedBy(error, t("alignments.failed.undo"));
        if (error instanceof UnknownOutcome) decision.problem.again = () => undo(decision, true).then(() => null);
        if (notEditor(error)) list.shut();
      }
    }
    if (decision.undone) decision.back = null;
    decision.busy = false;
    if (!decision.undone) return;
    recount();
    await list.reload();
    if (focusIsFree()) list.focusOn(id);
    if (focusIsFree()) document.getElementById(decisionId(decision))?.focus();
  }

  return { decisions, said, revocable, paired, say, acts: { confirm, relate, reject, set, close, undo } };
}

export type AlignmentActs = ReturnType<typeof useAlignmentDecisions>["acts"];
