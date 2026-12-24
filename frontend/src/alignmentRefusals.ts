// Why a decision on an alignment did not go through (plan M3c D4; alignmentDecisions.ts), beside what the review of
// concepts says of its own (conceptRefusals.ts): the entry that is the same as the concept already, and a request
// that may simply be sent once more.
import { ApiError, type AlignmentReviewItem } from "@/api";
import { codeOf, isLost, type Refused } from "@/conceptRefusals";

/** `rival`: the entry that is the same as the concept already, and where it is read. */
export interface AlignmentRefused extends Refused {
  rival?: { alignment: string; concept: string };
}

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

function namedRival(error: unknown): AlignmentRefused["rival"] {
  if (!(error instanceof ApiError) || error.code !== "exact_match_exists") return undefined;
  const { alignment_id: alignment, concept_id: concept } = error.details;
  return typeof alignment === "string" && typeof concept === "string" ? { alignment, concept } : undefined;
}

/** The row's own is no rival of it: another made it exact meanwhile, and the row is old. */
const isOwn = (error: unknown, item: AlignmentReviewItem) => namedRival(error)?.alignment === (item.alignment?.id ?? null);

export const rivalOf = (error: unknown, item: AlignmentReviewItem) => (isOwn(error, item) ? undefined : namedRival(error));

/** Refused since something stands otherwise than shown: the list is read again. */
export const isOutdated = (error: unknown, item: AlignmentReviewItem) => OUTDATED.has(codeOf(error)) || isOwn(error, item);

/** Refused for that alone. */
export const isMeanwhile = (error: unknown, item: AlignmentReviewItem) => MEANWHILE.has(codeOf(error)) || isOwn(error, item);

/** The answer to a request that does nothing twice was lost: it is simply to be sent once more. */
export class NoAnswer extends Error {}

export async function repeatable<T>(request: Promise<T>): Promise<T> {
  try {
    return await request;
  } catch (error) {
    if (isLost(error)) throw new NoAnswer();
    throw error;
  }
}
