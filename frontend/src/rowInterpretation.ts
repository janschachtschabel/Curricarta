// What was read of one row of a document's tree, and what an editor does about it (plan M3b H1; RowInterpretation.vue):
// a statement's decompositions and links, or the links of a node's title, in one shape; reviewed, or linked to a
// concept chosen, and read again after. A row changed meanwhile is read again too, and what was asked for not done:
// the editor decides on what they see now.
import type { Ref } from "vue";

import {
  ApiError,
  getNodeInterpretation,
  getStatementInterpretation,
  linkConcept,
  reviewInterpretation,
  type ConceptHit,
  type ConceptLink,
  type Decomposition,
  type InterpretationItem,
  type LinkHolder,
} from "@/api";
import { isolate } from "@/bidi";
import type { Row } from "@/documentTree";
import { t } from "@/i18n/de";
import { conceptName } from "@/interpretationWords";
import { failureNotice, type Notice } from "@/notice";
import { statusIri, statusWord, type ReviewStatus } from "@/reviewStatus";

/** What was read of a row, a statement's or a node's. */
export interface RowReading {
  decompositions: Decomposition[];
  /** Of the row itself. */
  links: ConceptLink[];
  labels: Record<string, string>;
}

/** How setting a link went: the link's id, or why it was not set. */
export type Linked = { link: string } | { problem: Notice };

/** What the parts of the section may do; each says how it went, a failure is the asker's to show. */
export interface RowActs {
  /** Sets the status of a decomposition or a link, named `name`; why it failed, or null. */
  review: (item: InterpretationItem, status: ReviewStatus, name: string) => Promise<Notice | null>;
  /** Links the holder to the concept, in place of `replaces` where it is given. */
  link: (holder: LinkHolder, hit: ConceptHit, replaces: ConceptLink | null) => Promise<Linked>;
}

/** The refusals that say the row stands otherwise than it was read. */
const CHANGED: ReadonlySet<string> = new Set(["stale_revision", "no_link", "holder_unfit"]);

export async function readRow(documentId: string, row: Row): Promise<RowReading> {
  if (row.kind === "statement") return getStatementInterpretation(documentId, row.statement.id);
  const { links } = await getNodeInterpretation(documentId, row.node.id);
  return { decompositions: [], links, labels: {} };
}

/**
 * The acts of a row's section: `load` reads it again, `say` tells how it went once the page shows it. What the
 * keyboard rested on may be gone by then: `settle` takes it to the section's heading, and tells whether it did.
 */
export function rowActs(
  documentId: Ref<string>,
  { load, say, settle }: { load: () => Promise<void>; say: (words: string) => void; settle: () => Promise<boolean> },
): RowActs {
  async function changed(error: unknown): Promise<boolean> {
    if (!(error instanceof ApiError) || !error.code || !CHANGED.has(error.code)) return false;
    await load();
    return true;
  }

  return {
    async review(item, status, name) {
      try {
        await reviewInterpretation(documentId.value, status, [item]);
      } catch (error) {
        if (!(await changed(error))) return failureNotice(error, t("interpretation.row.reviewFailed"));
        say(t("interpretation.row.changed"));
        await settle();
        return null;
      }
      await load();
      say(t("interpretation.row.reviewed", { name: isolate(name), status: statusWord(statusIri(status)) }));
      await settle();
      return null;
    },
    async link(holder, hit, replaces) {
      let id: string;
      try {
        ({ id } = await linkConcept(documentId.value, holder, hit.id, replaces && { id: replaces.id, revision: replaces.revision }));
      } catch (error) {
        if (!(await changed(error))) return { problem: failureNotice(error, t("interpretation.concepts.linkFailed")) };
        // what is asked for is no longer to be had here: the picker went, and its problem with it
        if (await settle()) say(t("interpretation.row.changed"));
        return { problem: { text: t("interpretation.row.changed"), failed: true } };
      }
      await load();
      say(t("interpretation.concepts.chosen", { name: isolate(conceptName(hit)) }));
      return { link: id };
    },
  };
}
