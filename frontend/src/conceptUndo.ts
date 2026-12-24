// Taking back what was decided on this visit (plan M3b H2; conceptDecisions.ts, ConceptDecisions.vue): a rejection at
// once, a merge step by step, the last first. What others changed since is left as it is, and counted.
import { ApiError, getConcept, reopenProposals, undoMerge, type Concept, type ConceptBrief, type SeenConcept } from "@/api";
import type { ConceptProposals } from "@/conceptProposals";
import { MEANWHILE, UnknownOutcome, codeOf, refusedBy, seen, tookEffect, type ConceptTarget, type Refused, type Send } from "@/conceptRefusals";
import type { Run, Runs } from "@/conceptRuns";
import { messages, t } from "@/i18n/de";
import { spoken, type ConceptNamed } from "@/interpretationWords";

export interface Decision {
  id: number;
  kind: "confirmed" | "rejected" | "merged";
  name: ConceptNamed;
  /** What it was merged into. */
  target: ConceptTarget | null;
  /** The concept confirmed. */
  concept: string | null;
  /** What is still to be taken back; empty where nothing is. */
  open: SeenConcept[];
  /** How many proposals it was made on, and how many of these others changed since. */
  total: number;
  elsewhere: number;
  undone: "undone" | "elsewhere" | null;
  /** Its undo, while that goes on. */
  run: Run | null;
  problem: Refused | null;
  /** Confirmed competencies that go on naming the target. */
  keeping: ConceptBrief[];
}

/** Undoes the merge of `one`; an answer lost, it is looked whether it is merged no more. */
export function undoOne(send: Send, one: SeenConcept, lookOnly = false): Promise<{ concept: Concept; keeping: ConceptBrief[] }> {
  const look = async () => {
    const concept = await getConcept(one.id);
    return concept.state === "proposed" || concept.state === "confirmed" ? { concept, keeping: [] } : null;
  };
  return send(`undo ${one.id}`, () => undoMerge(seen(one)), look, lookOnly);
}

export function useConceptUndo(list: ConceptProposals, runs: Runs, send: Send, say: (message: string) => void) {
  /** `lookOnly`: whether the step whose outcome is unknown took effect, and no further one. */
  async function takeBack(decision: Decision, run: Run, lookOnly: boolean): Promise<void> {
    if (decision.kind === "rejected") {
      const { open } = decision;
      const { revisions } = await send(`reopen ${open[0].id}`, () => reopenProposals(open.map(seen)), () => tookEffect("proposed", open), lookOnly);
      list.mine(revisions);
      decision.open = [];
      return;
    }
    // the last merged first: what was merged later may rest on what was before
    while (decision.open.length && !run.stopped) {
      const { concept, keeping } = await undoOne(send, decision.open[decision.open.length - 1], lookOnly);
      list.mine([concept]);
      decision.open.pop();
      run.done += 1;
      const known = new Set(decision.keeping.map(({ id }) => id));
      decision.keeping.push(...keeping.filter(({ id }) => !known.has(id)));
      if (lookOnly) return;
    }
  }

  /** What a refusal says stands otherwise is looked at: still so, it goes on at its revision now, else it is left out. */
  async function lookAgain(decision: Decision, { details }: ApiError): Promise<void> {
    const [changed] = Array.isArray(details.stale) ? (details.stale as { id?: string }[]) : [];
    const id = changed?.id ?? (details.concept_id as string | undefined) ?? decision.open[decision.open.length - 1].id;
    let still: SeenConcept[] = [];
    try {
      const now = await getConcept(id);
      if (now.state === decision.kind && now.merged_into?.id === decision.target?.id) still = [seen(now)];
    } catch (error) {
      if (codeOf(error) !== "no_concept") return; // not known: the way back stays
    }
    const before = decision.open.length;
    decision.open = decision.open.flatMap((one) => (one.id === id ? still : [one]));
    decision.elsewhere += before - decision.open.length;
  }

  function conclude(decision: Decision): void {
    decision.undone = decision.elsewhere === decision.total ? "elsewhere" : "undone";
    if (decision.undone === "elsewhere") return;
    const { target } = decision;
    const name = spoken(decision.name);
    say(target ? t("conceptReview.said.split", { name, target: spoken(target) }) : t("conceptReview.said.reopened", { name }));
  }

  return async function undo(decision: Decision, lookOnly = false): Promise<void> {
    if (decision.run) return;
    const before = decision.open.length;
    const run = (decision.run = runs.begin("undo", before));
    let failure: unknown = null;
    try {
      await takeBack(decision, run, lookOnly);
    } catch (error) {
      failure = error;
      if (error instanceof ApiError && MEANWHILE.has(codeOf(error))) await lookAgain(decision, error);
    }
    runs.end(run);
    decision.run = null;
    if (runs.left()) return;
    const count = decision.open.length;
    decision.problem = null;
    if (!count) conclude(decision);
    else if (failure) {
      const text = count < before ? t("conceptReview.failed.undoPart", { count }) : t("conceptReview.failed.undo");
      const problem = refusedBy(failure, text, messages.conceptReview.failed.undoRefused);
      if (failure instanceof UnknownOutcome) problem.again = () => undo(decision, true).then(() => null);
      decision.problem = problem;
    } else say(t("conceptReview.failed.undoPart", { count }));
    void list.reload();
  };
}
