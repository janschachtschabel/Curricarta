// The editors' decisions on alignments (plan M3c D4; AlignmentReviewView.vue): each sent at the revisions the page
// shows, kept for this visit with what takes it back, and said. What another changed meanwhile is read again before
// the refusal is told, what was chosen left as it is. A verdict whose answer was lost is looked up at the concept
// before anything is told (conceptRefusals.ts); setting an entry and closing a case may simply be sent once more.
import { computed, reactive, ref } from "vue";

import {
  ApiError,
  closeAlignmentCase,
  getConcept,
  reviewAlignment,
  setAlignment,
  type Alignment,
  type AlignmentReviewItem,
  type AlignmentSystem,
  type AlignmentVerdict,
  type AtRevision,
  type AuthorityEntry,
  type ReviewStatus,
} from "@/api";
import { keyOf, notEditor, type AlignmentList } from "@/alignmentList";
import { isolate } from "@/bidi";
import { UnknownOutcome, codeOf, isLost, refusedBy, seen, useSending, type Refused } from "@/conceptRefusals";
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
}

export interface AlignmentDecision {
  id: number;
  kind: "confirmed" | "set" | "rejected" | "closed";
  name: string;
  system: AlignmentSystem;
  /** The entry's label; none of a case closed. */
  target: string | null;
  /** None where nothing takes it back, or it was. */
  back: WayBack | null;
  undone: "undone" | "elsewhere" | null;
  busy: boolean;
  problem: Refused | null;
}

/** Why a decision was refused; `rival`: the entry that is the same as the concept already, and where it is read. */
export interface AlignmentRefused extends Refused {
  rival?: { alignment: string; concept: string };
}

/** Refused since something stands otherwise than shown: the list is read again. */
const OUTDATED: ReadonlySet<string> = new Set([
  "stale_revision",
  "no_alignment",
  "no_concept",
  "concept_not_confirmed",
  "no_open_case",
  "proposal_waiting",
]);
/** Those whose own words say no more than that. */
const MEANWHILE: ReadonlySet<string> = new Set(["stale_revision", "no_alignment", "no_open_case"]);

function rivalOf(error: unknown): AlignmentRefused["rival"] {
  if (!(error instanceof ApiError) || error.code !== "exact_match_exists") return undefined;
  const { alignment_id: alignment, concept_id: concept } = error.details;
  return typeof alignment === "string" && typeof concept === "string" ? { alignment, concept } : undefined;
}

/** Where the page tells of a decision; the keyboard goes there where its row is not shown. */
export const decisionId = ({ id }: AlignmentDecision): string => `alignment-decision-${id}`;

/** A request that does nothing twice: an answer lost, it is simply to be sent once more, and that is said. */
async function repeatable<T>(request: Promise<T>): Promise<T> {
  try {
    return await request;
  } catch (error) {
    if (isLost(error)) throw new NoAnswer();
    throw error;
  }
}
class NoAnswer extends Error {}

/** `recount`: what there is to do changed. */
export function useAlignmentDecisions(list: AlignmentList, recount: () => void) {
  const decisions = ref<AlignmentDecision[]>([]);
  /** What was done last, read out and shown, and the decision it is of. */
  const said = ref("");
  const saidOf = ref<number | null>(null);
  const send = useSending();
  let serial = 0;

  function say(message: string, decision: number | null = null): void {
    said.value = sayAnew(said.value, message);
    saidOf.value = decision;
  }

  /** The decision last said, while it can be taken back. */
  const revocable = computed(() => decisions.value.find(({ id, back }) => id === saidOf.value && back) ?? null);

  function refuse(error: unknown, failed: string, act: (lookOnly: boolean) => Promise<void>, item: AlignmentReviewItem): AlignmentRefused {
    const refused: AlignmentRefused = { ...refusedBy(error, failed), rival: rivalOf(error) };
    if (error instanceof NoAnswer) refused.notice = { text: t("alignments.failed.noAnswer"), failed: true };
    if (error instanceof UnknownOutcome) refused.again = () => attempt(failed, item, act, true);
    if (notEditor(error)) list.shut();
    return refused;
  }

  /** Does `act`; what it was refused by, the list read again where that says it is old. */
  async function attempt(
    failed: string,
    item: AlignmentReviewItem,
    act: (lookOnly: boolean) => Promise<void>,
    lookOnly = false,
  ): Promise<AlignmentRefused | null> {
    try {
      await act(lookOnly);
      return null;
    } catch (error) {
      const refused = refuse(error, failed, act, item);
      if (!OUTDATED.has(codeOf(error))) return refused;
      recount();
      if (!(await list.reload())) return refused;
      if (MEANWHILE.has(codeOf(error))) refused.notice = { text: t("conceptReview.failed.meanwhile"), failed: true };
      if (!list.has(keyOf(item))) say(t("alignments.said.gone", { name: nameOf(item) }));
      return refused;
    }
  }

  const nameOf = (item: AlignmentReviewItem) => isolate(conceptName(item.concept));

  function keep(kind: AlignmentDecision["kind"], item: AlignmentReviewItem, target: string | null, back: WayBack | null): number {
    const id = ++serial;
    const { system, concept } = item;
    decisions.value.unshift(
      reactive({ id, kind, name: conceptName(concept), system, target, back, undone: null, busy: false, problem: null }),
    );
    return id;
  }

  /** The row goes, and what is left is read again behind the reader. */
  async function done(item: AlignmentReviewItem, gone: boolean): Promise<void> {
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
      const now = (await getConcept(concept)).alignments.find((one) => one.id === id);
      if (!now) return verdict.status === "rejected" ? { id, revision: verdict.revision + 1 } : null;
      const { relation = now.relation } = verdict;
      const stands = now.review_status === statusIri(verdict.status) && now.relation === relation && now.revision > verdict.revision;
      return stands ? seen(now) : null;
    };
    return send(`${verdict.status} ${id}`, () => reviewAlignment(id, verdict), look, lookOnly);
  }

  /** `relation`: the one chosen. The one it has is not named, so that the proposal stays whose it is. */
  function confirm(item: AlignmentReviewItem, alignment: Alignment, relation: string): Promise<AlignmentRefused | null> {
    const concept = seen(item.concept);
    const chosen = relation === alignment.relation ? {} : { relation };
    return attempt(t("alignments.failed.confirm"), item, async (lookOnly) => {
      const verdict: AlignmentVerdict = { status: "confirmed", revision: alignment.revision, concept, ...chosen };
      const now = await judge(alignment.id, verdict, concept.id, lookOnly);
      const { label } = alignment.target;
      const id = keep("confirmed", item, label, { alignment: now, status: "proposed", concept });
      say(t("alignments.said.linked", { name: nameOf(item), target: isolate(label) }), id);
      await done(item, true);
    });
  }

  /** Rejects the row's alignment, or one that stands in its way, read at the concept `at`. */
  function reject(item: AlignmentReviewItem, alignment: Alignment, at = seen(item.concept)): Promise<AlignmentRefused | null> {
    return attempt(t("alignments.failed.reject"), item, async (lookOnly) => {
      const now = await judge(alignment.id, { status: "rejected", revision: alignment.revision }, at.id, lookOnly);
      const { label } = alignment.target;
      const status = statusOf(alignment.review_status) ?? "proposed";
      const id = keep("rejected", item, label, { alignment: now, status, concept: at });
      say(t("alignments.said.rejected", { name: nameOf(item), target: isolate(label) }), id);
      await done(item, alignment.id === item.alignment?.id);
    });
  }

  /** Links an entry chosen by hand. A proposal of another entry stays to be decided on, and that is said. */
  function set(item: AlignmentReviewItem, entry: AuthorityEntry, relation: string): Promise<AlignmentRefused | null> {
    const { concept, system, alignment } = item;
    return attempt(t("alignments.failed.set"), item, async () => {
      const made = await repeatable(setAlignment(concept.id, { system, entry_id: entry.id, relation, revision: concept.revision }));
      const id = keep("set", item, entry.label, { alignment: made, status: "proposed", concept: seen(concept) });
      const words = { name: nameOf(item), target: isolate(entry.label) };
      const beside = alignment !== null && alignment.id !== made.id;
      say(beside ? t("alignments.said.linkedBeside", { ...words, other: isolate(alignment.target.label) }) : t("alignments.said.linked", words), id);
      await done(item, !beside);
    });
  }

  function close(item: AlignmentReviewItem): Promise<AlignmentRefused | null> {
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
    const verdict: AlignmentVerdict = { status: back.status, revision, ...(back.status === "confirmed" ? { concept: back.concept } : {}) };
    try {
      await judge(id, verdict, back.concept.id, lookOnly);
      decision.undone = "undone";
      say(t("alignments.said.undone", { name: isolate(decision.name), target: isolate(decision.target ?? "") }));
    } catch (error) {
      if (codeOf(error) === "stale_revision" || codeOf(error) === "no_alignment") decision.undone = "elsewhere";
      else {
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

  return { decisions, said, revocable, say, acts: { confirm, reject, set, close, undo } };
}

export type AlignmentActs = ReturnType<typeof useAlignmentDecisions>["acts"];
