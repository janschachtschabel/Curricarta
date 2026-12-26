// What a reading found changed of a row the editors chose (plan M4 A2): what they see is what is sent, so a chosen row
// that is another by now is chosen no more, and says which part changed (settlingList.ts).
import type { SettlingRow } from "@/api";

/** The parts of a row, each with what it is told by. */
const PARTS = {
  state: ({ state }) => state,
  title: ({ title, sector, regions, valid_from, issued }) => [title, sector, regions, valid_from, issued],
  checked: ({ checked_run, check_failed }) => [checked_run, check_failed],
  work: ({ work }) => work,
  issuer: ({ issuer }) => issuer,
  edition: ({ edition }) => edition,
  violations: ({ violations }) => violations,
  rights: ({ rights_status }) => rights_status,
  facets: ({ facets }) => facets,
  statements: ({ statements }) => [statements.looked_at, statements.all],
  later: ({ later_revision }) => later_revision,
  withdrawn: ({ withdrawn_at }) => withdrawn_at,
  named: ({ named }) => named,
  proposal: ({ proposal }) => proposal,
  // which there are, not whether one is frozen by now: chosen together, the first goes ahead of the next
  editions: ({ other_editions }) => (other_editions ?? []).map(({ id }) => id).sort(),
} satisfies Record<string, (row: SettlingRow) => unknown>;

export type ChangedPart = keyof typeof PARTS;
/** Read with the proposals alone. */
const WITH_PROPOSALS: ReadonlySet<ChangedPart> = new Set(["proposal", "editions"]);

/** `proposals`: whether they were read this time. The answers are JSON of one route: the same fields in one order. */
export function changedParts(before: SettlingRow, now: SettlingRow, proposals = true): ChangedPart[] {
  return (Object.keys(PARTS) as ChangedPart[]).filter(
    (part) => (proposals || !WITH_PROPOSALS.has(part)) && JSON.stringify(PARTS[part](before)) !== JSON.stringify(PARTS[part](now)),
  );
}
