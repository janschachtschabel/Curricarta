// What a document's page shows an account of it (plan M4v A5; DocumentView.vue, DocumentWays.vue), by what the server
// says of the account's part in it: who edits it all, who only reads it what is published. What is left out is not asked
// for either - the server would refuse it.
import type { CurriculumDocument } from "@/api";
import { isEditor } from "@/session";

export interface Told {
  /** Its working state - extraction, units, findings, interpretation - and the ways to change it. */
  working: boolean;
  /** Its runs: also an owner's whose entry was closed to them. */
  runs: boolean;
  /** What stands in it: not to that owner, unless it is published. */
  content: boolean;
  /** Its publication: how it stands, and what the account may do about it. */
  publication: boolean;
  /** Its graph, which holds the wording: not where that is withheld. */
  graph: boolean;
  /** An import's file for MEM-Schule. */
  memExport: boolean;
}

export function toldOf(one: CurriculumDocument): Told {
  const frozen = one.frozen_at !== null;
  const content = one.may_edit || one.published_at !== null;
  return {
    working: one.may_edit,
    runs: one.may_edit || one.own,
    content,
    publication: frozen && one.mem === null && (one.own || one.may_withdraw || isEditor()),
    graph: frozen && content && one.wording === "full",
    memExport: one.may_edit && one.mem !== null,
  };
}
