// The editors' decisions on concepts (plan M3b H2; ConceptReviewView.vue): each sent at the revisions the page shows,
// kept for this visit with what takes it back (conceptUndo.ts), and said. What another changed meanwhile is read again
// before the refusal is told, what was typed left as it is. Merging takes one concept a request, so a proposal of
// several documents is merged step by step (conceptRuns.ts), and what was done when one fails stands.
import { reactive, ref } from "vue";

import { changeConcept, confirmProposals, getConcept, mergeConcept, rejectProposals, reopenProposals, type Concept, type ConceptFields, type SeenConcept } from "@/api";
import type { ConceptProposals, Listed } from "@/conceptProposals";
import { MEANWHILE, UnknownOutcome, isOfTarget, refusedBy, seen, tookEffect, useSending, type ConceptTarget, type Refused } from "@/conceptRefusals";
import { useRuns, type Run } from "@/conceptRuns";
import { undoOne, useConceptUndo, type Decision } from "@/conceptUndo";
import { messages, t } from "@/i18n/de";
import { spoken, type ConceptNamed } from "@/interpretationWords";
import { sayAnew } from "@/liveRegion";

/** Read again likewise, but the refusal's own words say what to do. */
const REREAD: ReadonlySet<string> = new Set(["content_not_confirmed"]);

/** What an entry proposes, by the name it is shown under. */
export function namedOf({ group }: Listed): ConceptNamed {
  const [first] = group.proposals;
  return { label: group.label, qualifier: first.qualifier, language: first.language };
}

// as the server keeps a name
const kept = (words: string) => words.normalize("NFC").replace(/\s+/g, " ").trim();

/** The concept, where its fields are as `fields` asked for. */
function holding(now: Concept, fields: Partial<ConceptFields>): Concept | null {
  const { label = now.label, qualifier = now.qualifier, granularity = now.granularity } = fields;
  return kept(label) === kept(now.label) && kept(qualifier) === kept(now.qualifier) && granularity === now.granularity ? now : null;
}

interface About {
  /** The entry it is made on. */
  item?: Listed;
  /** What is merged into. */
  target?: ConceptTarget;
  /** What a refusal's code means of it (refusedBy). */
  words?: Partial<Record<string, string>>;
}

export function useConceptDecisions(list: ConceptProposals) {
  const decisions = ref<Decision[]>([]);
  /** What was done last, read out and shown. */
  const said = ref("");
  const runs = useRuns();
  const send = useSending();
  let serial = 0;

  function say(message: string): void {
    said.value = sayAnew(said.value, message);
  }

  /** Does `act`; what it was refused by, the list read again where that says it is old. */
  async function attempt(failed: string, act: (lookOnly: boolean) => Promise<void>, about: About = {}, lookOnly = false): Promise<Refused | null> {
    try {
      await act(lookOnly);
      return null;
    } catch (error) {
      if (about.item) list.hold(about.item.key, error instanceof UnknownOutcome);
      const refused = refusedBy(error, failed, about.words);
      if (error instanceof UnknownOutcome) refused.again = () => attempt(failed, act, about, true);
      const { code = "" } = refused;
      if (runs.left() || (!MEANWHILE.has(code) && !REREAD.has(code))) return refused;
      const { item, target } = about;
      refused.target = target && (await isOfTarget(error, target));
      const current = await list.reload();
      refused.reread = true;
      if (refused.target && target) refused.notice = { text: t("conceptReview.failed.target", { name: spoken(target) }), failed: true };
      else if (current && MEANWHILE.has(code)) refused.notice = { text: t("conceptReview.failed.meanwhile"), failed: true };
      if (current && item && !list.has(item.key)) say(t("conceptReview.said.gone", { name: spoken(namedOf(item)) }));
      return refused;
    }
  }

  function keep(kind: Decision["kind"], name: ConceptNamed, more: Partial<Decision>): Decision {
    const nothing = { target: null, concept: null, open: [], elsewhere: 0, undone: null, run: null, problem: null, keeping: [] };
    const decision = reactive<Decision>({ id: ++serial, kind, name, ...nothing, total: more.open?.length ?? 0, ...more });
    decisions.value.unshift(decision);
    return decision;
  }

  /** The entry goes, and the list is read again behind the reader: others may have changed with it. */
  async function done(item: Listed, message: string): Promise<void> {
    say(message);
    list.hold(item.key, false);
    await list.remove(item.key);
    void list.reload();
  }

  function confirm(item: Listed, fields: ConceptFields): Promise<Refused | null> {
    const proposals = item.group.proposals.map(seen);
    const look = async () => {
      const now = await getConcept(proposals[0].id);
      return now.state === "confirmed" ? holding(now, fields) : null;
    };
    const act = async (lookOnly: boolean) => {
      const concept = await send(`confirm ${proposals[0].id}`, () => confirmProposals(proposals, fields), look, lookOnly);
      keep("confirmed", concept, { concept: concept.id });
      await done(item, t("conceptReview.said.confirmed", { name: spoken(concept) }));
    };
    return attempt(t("conceptReview.failed.confirm"), act, { item });
  }

  function reject(item: Listed): Promise<Refused | null> {
    const proposals = item.group.proposals.map(seen);
    const act = async (lookOnly: boolean) => {
      const { revisions } = await send(`reject ${proposals[0].id}`, () => rejectProposals(proposals), () => tookEffect("rejected", proposals), lookOnly);
      const name = namedOf(item);
      keep("rejected", name, { open: revisions });
      await done(item, t("conceptReview.said.rejected", { name: spoken(name) }));
    };
    return attempt(t("conceptReview.failed.reject"), act, { item });
  }

  /** Merges `concepts`, all called `name`, into `target`; `item` is the entry they are, `begun` gets the run to stop it by. */
  async function merge(
    concepts: SeenConcept[],
    name: ConceptNamed,
    target: ConceptTarget,
    { item, begun }: { item?: Listed; begun?: (run: Run) => void } = {},
  ): Promise<Refused | null> {
    const total = concepts.length;
    let count = 0;
    let decision: Decision | null = null;
    let fresh: SeenConcept[] = [];

    async function step(lookOnly: boolean): Promise<void> {
      const { id, revision } = concepts[count];
      const look = async () => {
        const now = await getConcept(id);
        return now.state === "merged" && now.merged_into?.id === target.id ? now : null;
      };
      fresh.push(seen(await send(`merge ${id} ${target.id}`, () => mergeConcept({ id, revision }, target.id), look, lookOnly)));
      count += 1;
    }

    /** What was merged gets its way back: with the rest of this merge while that is still to be taken back. */
    function record(): void {
      if (decision?.open.length && !decision.run) {
        decision.open.push(...fresh);
        decision.total += fresh.length;
      } else if (fresh.length) decision = keep("merged", name, { target, open: fresh });
      fresh = [];
    }

    async function conclude(refused: Refused | null): Promise<Refused | null> {
      if (item) list.drop(item.key, fresh);
      record();
      if (runs.left()) return null;
      const message = t("conceptReview.said.merged", { name: spoken(name), target: spoken(target) });
      if (!refused && count === total && item) await done(item, message);
      else {
        if (!refused) say(count === total ? message : t("conceptReview.said.mergeStopped", { done: count, total }));
        if (count && !refused?.reread) await list.reload();
      }
      if (!refused) return null;
      if (refused.again) refused.again = async () => conclude(await attempt(t("conceptReview.failed.merge"), step, { item, target }, true));
      if (!count) return refused;
      const { notice, code = "" } = refused;
      const why = refused.target || refused.again || MEANWHILE.has(code) ? notice.text : notice.explanation;
      return { ...refused, reread: true, notice: { ...notice, text: t("conceptReview.failed.mergePart", { done: count, total }), explanation: why } };
    }

    const run = runs.begin("merge", total);
    begun?.(run);
    const act = async () => {
      while (count < total && !run.stopped) {
        await step(false);
        run.done = count;
      }
    };
    const refused = await attempt(t("conceptReview.failed.merge"), act, { item, target });
    runs.end(run);
    return conclude(refused);
  }

  /** The rejection of one concept taken back, the keyboard to its entry. */
  async function reopen(concept: ConceptTarget): Promise<Refused | null> {
    const refused = await attempt(t("conceptReview.failed.undo"), async (lookOnly) => {
      const now = await getConcept(concept.id);
      if (now.state === "rejected") {
        await send(`reopen ${now.id}`, () => reopenProposals([seen(now)]), () => tookEffect("proposed", [now]), lookOnly);
      }
      say(t("conceptReview.said.reopened", { name: spoken(concept) }));
    });
    if (!refused) {
      await list.reload();
      await find(concept.id);
    }
    return refused;
  }

  async function find(id: string): Promise<void> {
    if (!(await list.find(id))) say(t("conceptReview.said.contentGone"));
  }

  /** One merge taken back that was not made on this visit. */
  function split(concept: Concept): Promise<Refused | null> {
    const act = async (lookOnly: boolean) => {
      const undone = await undoOne(send, concept, lookOnly);
      list.mine([undone.concept]);
      const target = concept.merged_into ?? concept;
      say(t("conceptReview.said.split", { name: spoken(concept), target: spoken(target) }));
      await list.reload();
    };
    return attempt(t("conceptReview.failed.undo"), act, { words: messages.conceptReview.failed.undoRefused });
  }

  function change(concept: Concept, fields: Partial<ConceptFields>): Promise<Refused | null> {
    const look = async () => holding(await getConcept(concept.id), fields);
    return attempt(t("conceptReview.failed.change"), async (lookOnly) => {
      const now = await send(`change ${concept.id}`, () => changeConcept(concept.id, concept.revision, fields), look, lookOnly);
      list.mine([now]);
      for (const decision of decisions.value) if (decision.concept === now.id) decision.name = now;
      say(t("conceptReview.said.changed", { name: spoken(now) }));
      await list.reload();
    });
  }

  const undo = useConceptUndo(list, runs, send, say);
  return { decisions, said, running: runs.running, acts: { confirm, reject, merge, undo, reopen, find, split, change } };
}

export type ConceptActs = ReturnType<typeof useConceptDecisions>["acts"];
