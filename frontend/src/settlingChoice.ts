// Which rows of the editors' list may be chosen, and which are to be looked at first (plan M4 A2). Nothing is chosen
// beforehand; "choose all" leaves out every row with a doubt, which is chosen by itself. A row with violations goes on
// its document's page, a frozen one is published by itself.
import type { SettlingRow, SettlingState, SettlingUnsure } from "@/api";
import { openOfWork, openParts, type SettlingDraft, type WorkChoice } from "@/settlingDraft";

/** The two passes: gaps filled and checked; frozen and published. */
export type Pass = "check" | "freeze";

const PASS: Partial<Record<SettlingState, Pass>> = { gaps: "check", check_owed: "check", ready: "freeze" };

export function passOf({ state }: SettlingRow): Pass | null {
  return PASS[state] ?? null;
}

export function choosable(row: SettlingRow, draft: SettlingDraft, iriBase: boolean): boolean {
  switch (passOf(row)) {
    case "check":
      return row.state === "check_owed" || (!row.named && openParts(row, draft).length === 0);
    case "freeze":
      return iriBase;
    default:
      return false;
  }
}

export type Doubt = "at_odds" | "disagrees" | "unsure" | "same_work" | "check_failed" | "withdrawn" | "later" | "editions";

/**
 * Why no work is proposed, as far as it is a question yet: not once the editor wrote a whole one (`work`) - but one
 * alike there is stays one until a work there is is taken.
 */
export function unsureOf(row: SettlingRow, work?: WorkChoice): SettlingUnsure[] {
  const unsure = row.proposal?.unsure ?? [];
  if (!work || openOfWork(row, work).length) return unsure;
  return work.kind === "new" && row.proposal?.similar_works.length ? unsure.filter((why) => why === "similar") : [];
}

/** `work`: the one the editor wrote for it. */
export function doubtsOf(row: SettlingRow, work?: WorkChoice): Doubt[] {
  const found: Record<Doubt, boolean> = {
    at_odds: row.at_odds.length > 0,
    disagrees: row.disagrees.length > 0,
    // of the work of a row that has one: what keeps another from being proposed is no question here
    unsure: unsureOf(row, work).length > 0 && !row.at_odds.length,
    same_work: Boolean(row.proposal?.same_work.length),
    check_failed: row.check_failed !== null,
    withdrawn: row.withdrawn_at !== null,
    later: row.later_revision !== null,
    editions: Boolean(row.other_editions?.length),
  };
  return (Object.keys(found) as Doubt[]).filter((doubt) => found[doubt]);
}
