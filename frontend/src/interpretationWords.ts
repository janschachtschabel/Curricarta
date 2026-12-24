// A document's interpretation in the page's words (plan M3b H1): the chain's steps, how the statements stand, what
// was generated and what a person decided or chose, and a concept by its name. An unknown job kind or note is still
// said, or left out where its code would say nothing to an editor.
import type { BackCheck, ConceptBrief, ConceptHit, Decomposition, Interpretation, Run } from "@/api";
import { isolate } from "@/bidi";
import { messages, t } from "@/i18n/de";
import { CV, statusOf } from "@/reviewStatus";

const HUMAN = `${CV}orig_human`;
const STEPS: Record<string, "run" | "embed" | "link"> = {
  "interpret.run": "run",
  "embed.run": "embed",
  "interpret.link": "link",
};
/** The fields of a decomposition in the order they read; a list's value by its label. */
export const FIELDS = [
  "action_text",
  "operator_iri",
  "object_text",
  "condition_text",
  "quality_criterion",
  "development_qualifier",
  "autonomy",
  "knowledge_type",
  "competence_dimension",
] as const satisfies readonly (keyof Decomposition)[];
/** Those that hold a list's value, by its IRI. */
export const LISTED: ReadonlySet<(typeof FIELDS)[number]> = new Set([
  "operator_iri",
  "autonomy",
  "knowledge_type",
  "competence_dimension",
]);

/** A step of the chain by its job's kind. */
export function stepWord(kind: string): string {
  return t(`interpretation.steps.${STEPS[kind] ?? "other"}`);
}

/** Whether a person chose it, not only decided on it. */
export function byPerson(row: { origin: string }): boolean {
  return row.origin === HUMAN;
}

/** Whether a person decided on it: a run leaves it alone. */
export function decidedOn(row: { origin: string; review_status: string }): boolean {
  return byPerson(row) || statusOf(row.review_status) !== "proposed";
}

/** Who it is from and how far it is reviewed, in one sentence: never by a colour or a sign alone. */
export function madeWords(row: { origin: string; review_status: string }): string {
  const status = statusOf(row.review_status) ?? "proposed";
  if (byPerson(row) && status === "confirmed") return t("interpretation.marks.human");
  return byPerson(row)
    ? t(`interpretation.marks.humanLater.${status === "rejected" ? "rejected" : "proposed"}`)
    : t(`interpretation.marks.machine.${status}`);
}

/** A concept by its label, with what tells homonyms apart. */
export function conceptName(concept: ConceptBrief | ConceptHit): string {
  const { label, qualifier } = concept;
  return qualifier ? t("interpretation.concepts.named", { label, qualifier }) : label;
}

/** The language to mark a concept's name with: none where it is the page's own. */
export function foreign(concept: ConceptBrief | ConceptHit): string | undefined {
  return concept.language === "de" ? undefined : concept.language;
}

/** A decomposition or a concept in quotation marks, with the action the concept stands at. */
export function quoted(name: string, at?: string): string {
  return at
    ? t("interpretation.row.quotedAt", { name: isolate(name), at: isolate(at) })
    : t("interpretation.row.quoted", { name: isolate(name) });
}

/** What the back check found, each a sentence; a note this page does not know says nothing. */
export function checkWords(checks: readonly BackCheck[]): string[] {
  const words: Partial<Record<string, string>> = messages.interpretation.decomposition.checks;
  return checks.flatMap((check) => words[check] ?? []);
}

/** The counts of the last run of a part, once it ended. */
function endedCounts(found: Interpretation, part: "decompose" | "link"): Record<string, number> {
  return found.runs.find((run) => run.part === part && run.finished_at)?.counts ?? {};
}

/** The statements a next run would decompose: `due` holds those too long too, which none does. */
export function dueCount(found: Interpretation): number {
  return Math.max(0, found.statements.due - (endedCounts(found, "decompose").too_long ?? 0));
}

/**
 * Whether a start may still do something though no statement is due: the chain broke off, texts were not linked, or
 * failed at what another model or a higher cap mends, or the document was changed - and so checked (X5) - since. The
 * status does not count the texts that wait, so in doubt they may.
 */
export function mayWait(found: Interpretation, runs: readonly Run[]): boolean {
  const link = found.runs.find((run) => run.part === "link");
  if (found.step?.status !== "done" || link?.outcome !== "done") return true;
  const { statements } = found;
  const failed = ["unanswered", "cut", "unformed"].some((kind) => link.counts[kind]);
  const since = Date.parse(link.started_at);
  return failed || statements.cut + statements.unformed > 0 || runs.some((run) => run.stage === "X5" && Date.parse(run.started_at) > since);
}

/**
 * How the statements stand, each count that is not zero as a sentence with what to do about it. Where no run can start,
 * what only a run changes is left out. The last runs say what they left open, once they ended.
 */
export function countLines(found: Interpretation): string[] {
  const { statements } = found;
  const [decompose, link] = [endedCounts(found, "decompose"), endedCounts(found, "link")];
  const startable = found.closed === null;
  const counts = {
    decomposed: statements.decomposed,
    unreviewed: statements.unreviewed,
    due: startable ? dueCount(found) : 0,
    unanswered: startable ? (decompose.unanswered ?? 0) : 0,
    too_long: decompose.too_long ?? 0,
    stale: statements.stale,
    cut: statements.cut,
    unformed: statements.unformed,
    linkUnanswered: startable ? (link.unanswered ?? 0) : 0,
    linkHeld: ["none", "cut", "unformed", "held", "too_long"].reduce((sum, kind) => sum + (link[kind] ?? 0), 0),
  };
  return (Object.keys(counts) as (keyof typeof counts)[])
    .filter((key) => counts[key] > 0)
    .map((key) => t(`interpretation.counts.${key}`, { count: counts[key] }));
}
