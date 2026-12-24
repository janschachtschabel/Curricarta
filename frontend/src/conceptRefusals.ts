// Why a decision on a concept did not go through (plan M3b H2; conceptDecisions.ts, conceptUndo.ts): the server's
// refusal and where it leads, or no answer at all. An answer lost says nothing about the decision - it may stand -, so
// the concept is looked at before anything is told; and where that fails too, the page says that it does not know.
import { ApiError, getConcept, type Concept, type SeenConcept } from "@/api";
import { t } from "@/i18n/de";
import type { ConceptNamed } from "@/interpretationWords";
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
  /** It is the concept to merge into that no longer takes one. */
  target?: boolean;
  /** The list was read again for it. */
  reread?: boolean;
  /** Not known whether it took effect: looks again, and sends nothing. */
  again?: () => Promise<Refused | null>;
}

/** Refused since something stands otherwise than shown: the list is read again. */
export const MEANWHILE: ReadonlySet<string> = new Set(["stale_revision", "concept_decided", "no_concept", "not_one_group", "not_merged"]);

export const seen = ({ id, revision }: SeenConcept): SeenConcept => ({ id, revision });
export const codeOf = (error: unknown): string => (error instanceof ApiError ? (error.code ?? "") : "");

export function refusedBy(error: unknown, failed: string): Refused {
  if (error instanceof UnknownOutcome) return { notice: { text: t("conceptReview.failed.unknown"), failed: true }, concepts: [] };
  const { code, details = {} } = error instanceof ApiError ? error : {};
  const { concept_id: one, concepts: several, field, problem } = details;
  const refused: Refused = { notice: failureNotice(error, failed), code, concepts: [] };
  if (typeof one === "string") refused.concepts = [one];
  else if (Array.isArray(several)) refused.concepts = several.filter((id) => typeof id === "string");
  if (code === "invalid_field" && typeof field === "string") return { ...refused, field, notice: { text: problemText(problem), failed: true } };
  return refused;
}

/** Whether `target` is what `error` refused: named by it, or - where it names none - there no more. */
export async function isOfTarget(error: unknown, target: ConceptTarget): Promise<boolean> {
  if (codeOf(error) === "concept_decided") return (error as ApiError).details.concept_id === target.id;
  if (codeOf(error) !== "no_concept") return false;
  return getConcept(target.id).then(
    () => false,
    (reason) => codeOf(reason) === "no_concept",
  );
}

// --- an answer that stayed away ---

/** Neither the decision's answer nor a look at the concept came through. */
export class UnknownOutcome extends Error {}

/** No answer, one cut off, or a server or proxy that failed on the way: the decision may stand all the same. */
const isLost = (error: unknown) => !(error instanceof ApiError) || error.kind === "network" || error.status >= 500;

/**
 * Sends a decision, told apart by `key`. `look` finds out whether one whose answer was lost took effect: its answer
 * then, else null. The next try of such a one may be refused for what it did itself, and is looked at likewise.
 */
export function useSending() {
  const unsure = new Set<string>();

  return async function send<T>(key: string, request: () => Promise<T>, look: () => Promise<T | null>, lookOnly = false): Promise<T> {
    let failure: unknown = new Error("looked up: not done");
    if (!lookOnly) {
      try {
        return await request();
      } catch (error) {
        if (!isLost(error) && !(unsure.has(key) && MEANWHILE.has(codeOf(error)))) throw error;
        if (isLost(error)) unsure.add(key);
        failure = error;
      }
    }
    const now = await look().catch((error: unknown) => {
      if (codeOf(error) === "no_concept") return null;
      throw new UnknownOutcome();
    });
    if (now === null) throw failure;
    unsure.delete(key);
    return now;
  };
}

export type Send = ReturnType<typeof useSending>;

const AT_ONCE = 8;

/** Whether all of `concepts` stand in `state` now: at which revisions, else null. */
export async function allIn(state: Concept["state"], concepts: SeenConcept[]): Promise<{ revisions: SeenConcept[] } | null> {
  const revisions: SeenConcept[] = [];
  for (let at = 0; at < concepts.length; at += AT_ONCE) {
    const read = await Promise.all(concepts.slice(at, at + AT_ONCE).map(({ id }) => getConcept(id)));
    if (read.some((now) => now.state !== state)) return null;
    revisions.push(...read.map(seen));
  }
  return { revisions };
}
