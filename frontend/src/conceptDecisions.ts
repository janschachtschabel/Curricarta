// The editors' decisions on concepts (plan M3b H2; ConceptReviewView.vue): each sent at the revisions the page shows,
// kept for this visit with what takes it back, and said. What another changed meanwhile is read again before the
// refusal is told, what was typed left as it is. Merging takes one concept a request, so a proposal of several
// documents is merged step by step, and what was done when one fails stands and can be taken back.
import { reactive, ref } from "vue";

import {
  ApiError,
  changeConcept,
  confirmProposals,
  getConcept,
  mergeConcept,
  rejectProposals,
  reopenProposals,
  undoMerge,
  type Concept,
  type ConceptBrief,
  type ConceptFields,
  type SeenConcept,
} from "@/api";
import { isolate } from "@/bidi";
import type { ConceptProposals, Listed } from "@/conceptProposals";
import { t } from "@/i18n/de";
import { conceptName, type ConceptNamed } from "@/interpretationWords";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { problemText } from "@/rowRefusals";

export type ConceptTarget = ConceptNamed & { id: string };

/** Why a decision was refused, and where that leads. */
export interface Refused {
  notice: Notice;
  code?: string;
  /** The concepts it names. */
  concepts: string[];
  /** The field it is about. */
  field?: string;
}

export interface Decision {
  id: number;
  kind: "confirmed" | "rejected" | "merged";
  name: ConceptNamed;
  /** What it was merged into. */
  target: ConceptNamed | null;
  /** The concept confirmed. */
  concept: string | null;
  /** What is still to be taken back; empty where nothing is. */
  open: SeenConcept[];
  undone: "undone" | "elsewhere" | null;
  busy: boolean;
  problem: Refused | null;
  /** Confirmed competencies that go on naming the target. */
  keeping: ConceptBrief[];
}

/** Refused since something stands otherwise than shown: the list is read again. */
const MEANWHILE: ReadonlySet<string> = new Set(["stale_revision", "concept_decided", "no_concept", "not_one_group", "not_merged"]);
/** Likewise, but the refusal's own words say what to do. */
const REREAD: ReadonlySet<string> = new Set(["content_not_confirmed"]);

const seen = ({ id, revision }: SeenConcept): SeenConcept => ({ id, revision });
const spoken = (concept: ConceptNamed) => isolate(conceptName(concept));

/** What an entry proposes, by the name it is shown under. */
export function namedOf({ group }: Listed): ConceptNamed {
  const [first] = group.proposals;
  return { label: group.label, qualifier: first.qualifier, language: first.language };
}

function refusedBy(error: unknown, failed: string): Refused {
  const { code, details = {} } = error instanceof ApiError ? error : {};
  const { concept_id: one, concepts: several, field, problem } = details;
  const refused: Refused = { notice: failureNotice(error, failed), code, concepts: [] };
  if (typeof one === "string") refused.concepts = [one];
  else if (Array.isArray(several)) refused.concepts = several.filter((id) => typeof id === "string");
  if (code === "invalid_field" && typeof field === "string") return { ...refused, field, notice: { text: problemText(problem), failed: true } };
  return refused;
}

export function useConceptDecisions(list: ConceptProposals) {
  const decisions = ref<Decision[]>([]);
  /** What was done last, read out and shown. */
  const said = ref("");
  let serial = 0;

  function say(message: string): void {
    said.value = sayAnew(said.value, message);
  }

  /** Does `act`; what it was refused by, the list read again where that says it is old. */
  async function attempt(failed: string, act: () => Promise<void>, item?: Listed): Promise<Refused | null> {
    try {
      await act();
      return null;
    } catch (error) {
      const refused = refusedBy(error, failed);
      const { code = "" } = refused;
      if (!MEANWHILE.has(code) && !REREAD.has(code)) return refused;
      const current = await list.reload();
      if (current && MEANWHILE.has(code)) refused.notice = { text: t("conceptReview.failed.meanwhile"), failed: true };
      if (current && item && !list.has(item.key)) say(t("conceptReview.said.gone", { name: spoken(namedOf(item)) }));
      return refused;
    }
  }

  function keep(kind: Decision["kind"], name: ConceptNamed, more: Partial<Decision>): void {
    const kept = { id: ++serial, kind, name, target: null, concept: null, open: [], undone: null, busy: false, problem: null, keeping: [] };
    decisions.value.unshift(reactive({ ...kept, ...more }));
  }

  /** The entry goes, and the list is read again behind the reader: others may have changed with it. */
  async function done(item: Listed, message: string): Promise<void> {
    say(message);
    await list.remove(item.key);
    void list.reload();
  }

  function confirm(item: Listed, fields: ConceptFields): Promise<Refused | null> {
    return attempt(
      t("conceptReview.failed.confirm"),
      async () => {
        const concept = await confirmProposals(item.group.proposals.map(seen), fields);
        keep("confirmed", concept, { concept: concept.id });
        await done(item, t("conceptReview.said.confirmed", { name: spoken(concept) }));
      },
      item,
    );
  }

  function reject(item: Listed): Promise<Refused | null> {
    return attempt(
      t("conceptReview.failed.reject"),
      async () => {
        const { revisions } = await rejectProposals(item.group.proposals.map(seen));
        const name = namedOf(item);
        keep("rejected", name, { open: revisions });
        await done(item, t("conceptReview.said.rejected", { name: spoken(name) }));
      },
      item,
    );
  }

  /** Merges `concepts`, all called `name`, into `target`; `item` is the entry they are, `step` hears how many are done. */
  async function merge(
    concepts: SeenConcept[],
    name: ConceptNamed,
    target: ConceptTarget,
    { item, step }: { item?: Listed; step?: (done: number) => void } = {},
  ): Promise<Refused | null> {
    const merged: SeenConcept[] = [];
    const refused = await attempt(
      t("conceptReview.failed.merge"),
      async () => {
        for (const concept of concepts) {
          merged.push(seen(await mergeConcept(seen(concept), target.id)));
          step?.(merged.length);
        }
      },
      item,
    );
    if (merged.length) keep("merged", name, { target, open: merged });
    if (refused) {
      if (!merged.length) return refused;
      await list.reload();
      const { notice, code = "" } = refused;
      const text = t("conceptReview.failed.mergePart", { done: merged.length, total: concepts.length });
      return { ...refused, notice: { ...notice, text, explanation: MEANWHILE.has(code) ? notice.text : notice.explanation } };
    }
    const message = t("conceptReview.said.merged", { name: spoken(name), target: spoken(target) });
    if (item) await done(item, message);
    else {
      say(message);
      await list.reload();
    }
    return null;
  }

  // --- taking back ---

  async function takeBack(decision: Decision): Promise<void> {
    if (decision.kind === "rejected") {
      await reopenProposals(decision.open.map(seen));
      decision.open = [];
      return;
    }
    // the last merged first: what was merged later may rest on what was before
    while (decision.open.length) {
      const { keeping } = await undoMerge(seen(decision.open[decision.open.length - 1]));
      decision.open.pop();
      const known = new Set(decision.keeping.map(({ id }) => id));
      decision.keeping.push(...keeping.filter(({ id }) => !known.has(id)));
    }
  }

  /** What a refusal says stands otherwise is looked at: still so, it goes on at its revision now, else it is left out. */
  async function lookAgain(decision: Decision, { details }: ApiError): Promise<void> {
    const [changed] = Array.isArray(details.stale) ? (details.stale as { id?: string }[]) : [];
    const id = changed?.id ?? (details.concept_id as string | undefined) ?? decision.open[decision.open.length - 1].id;
    try {
      const now = await getConcept(id);
      const still = now.state === decision.kind ? [seen(now)] : [];
      decision.open = decision.open.flatMap((one) => (one.id === id ? still : [one]));
    } catch (error) {
      if (!(error instanceof ApiError && error.code === "no_concept")) return; // not known: the way back stays
      decision.open = decision.open.filter((one) => one.id !== id);
    }
    if (!decision.open.length) decision.undone = "elsewhere";
  }

  async function undo(decision: Decision): Promise<void> {
    if (decision.busy) return;
    decision.busy = true;
    decision.problem = null;
    const before = decision.open.length;
    try {
      await takeBack(decision);
      decision.undone = "undone";
      const name = spoken(decision.name);
      const { target } = decision;
      say(target ? t("conceptReview.said.split", { name, target: spoken(target) }) : t("conceptReview.said.reopened", { name }));
    } catch (error) {
      const count = decision.open.length;
      const part = count < before;
      if (error instanceof ApiError && MEANWHILE.has(error.code ?? "")) await lookAgain(decision, error);
      if (decision.open.length) {
        decision.problem = refusedBy(error, part ? t("conceptReview.failed.undoPart", { count }) : t("conceptReview.failed.undo"));
      }
    }
    decision.busy = false;
    void list.reload();
  }

  /** The rejection of one concept taken back, the keyboard to its entry. */
  async function reopen(concept: ConceptTarget): Promise<Refused | null> {
    const refused = await attempt(t("conceptReview.failed.undo"), async () => {
      const now = await getConcept(concept.id);
      if (now.state === "rejected") await reopenProposals([seen(now)]);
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
    return attempt(t("conceptReview.failed.undo"), async () => {
      await undoMerge(seen(concept));
      const target = concept.merged_into ?? concept;
      say(t("conceptReview.said.split", { name: spoken(concept), target: spoken(target) }));
      await list.reload();
    });
  }

  function change(concept: Concept, fields: Partial<ConceptFields>): Promise<Refused | null> {
    return attempt(t("conceptReview.failed.change"), async () => {
      const now = await changeConcept(concept.id, concept.revision, fields);
      for (const decision of decisions.value) if (decision.concept === now.id) decision.name = now;
      say(t("conceptReview.said.changed", { name: spoken(now) }));
      await list.reload();
    });
  }

  return { decisions, said, acts: { confirm, reject, merge, undo, reopen, find, split, change } };
}

export type ConceptActs = ReturnType<typeof useConceptDecisions>["acts"];
