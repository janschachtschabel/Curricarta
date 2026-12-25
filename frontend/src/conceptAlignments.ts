// The rows an editor links a confirmed concept in, on its own page (plan M3d A2; ConceptAlignmentEditor.vue): one for
// each alignment, and an empty one for each system its class is aligned to and that has none. Read with the concept
// itself, which alone tells whether it still is one to link (backend app/api/concepts.py), and after each decision
// again. A row in which something is chosen stays, whatever another did meanwhile; only a concept that is confirmed
// no more takes all of them along.
import { nextTick, ref, shallowRef, watch, type Ref } from "vue";

import {
  getConcept,
  listAlignments,
  type Alignment,
  type AlignmentReviewItem,
  type AlignmentSystem,
  type Concept,
  type ConceptClass,
} from "@/api";
import type { DecisionList } from "@/alignmentDecisions";
import { notEditor, type RelationFacts } from "@/alignmentList";
import { keyOf, useAlignmentRows } from "@/alignmentRows";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";
import { statusIri } from "@/reviewStatus";

/** The systems a class is aligned to, as backend app/db/alignment_source.py has them. */
export const ALIGNED: Record<ConceptClass, readonly AlignmentSystem[]> = {
  content: ["wikidata", "gnd"],
  competency: ["esco"],
  area: [],
};
/** The order they are shown in. */
const SYSTEMS: readonly AlignmentSystem[] = ["wikidata", "gnd", "esco"];
export const CONCEPT_ALIGNMENTS_ID = "concept-alignments";

/** `kept`: whether something in the row of this key would go with it. */
export function useConceptAlignments(id: Ref<string>, kept: (key: string) => boolean = () => false) {
  const { items, focusAt, show, has, focusOn } = useAlignmentRows(CONCEPT_ALIGNMENTS_ID);
  /** As it was read last. */
  const concept = shallowRef<Concept | null>(null);
  const facts = shallowRef<RelationFacts>({ relations: [], labels: {} });
  /** The rows did not come, or are shown and may be old. */
  const failure = ref<Notice | null>(null);
  /** The account is no editor's (any more). */
  const closed = ref(false);
  /** Rows decided on: what is still chosen in them does not keep them. */
  const decided = new Set<string>();
  let asked = 0;
  let current = false;
  let latest: Promise<void> = Promise.resolve();

  function rowsOf(found: Concept): AlignmentReviewItem[] {
    if (found.state !== "confirmed") return [];
    const { id: own, revision, concept_class, label, qualifier, definition } = found;
    const rowOf = (system: AlignmentSystem, alignment: Alignment | null): AlignmentReviewItem => ({
      system,
      concept: { id: own, revision, concept_class, label, qualifier, definition },
      alignment,
      // neither is told of a concept's own alignments
      description: null,
      target_gone: false,
    });
    const read = found.alignments.map((alignment) => rowOf(alignment.system, alignment));
    const named = new Set(read.map(keyOf));
    const staying = (items.value ?? []).flatMap((row) => {
      const key = keyOf(row);
      if (named.has(key) || decided.has(key) || !kept(key)) return [];
      // the server names all but those rejected
      return [rowOf(row.system, row.alignment && { ...row.alignment, review_status: statusIri("rejected") })];
    });
    return SYSTEMS.flatMap((system) => {
      const rows = [...staying, ...read].filter((row) => row.system === system);
      return rows.length || !ALIGNED[concept_class].includes(system) ? rows : [rowOf(system, null)];
    });
  }

  async function read(given?: Concept): Promise<void> {
    const mine = ++asked;
    try {
      const [found, { relations, labels }] = await Promise.all([
        given ?? getConcept(id.value),
        facts.value.relations.length ? facts.value : listAlignments({ after: null, limit: 1, system: null }),
      ]);
      if (mine !== asked) return;
      current = true;
      failure.value = null;
      facts.value = { relations, labels };
      concept.value = found;
      const rows = rowsOf(found);
      decided.clear();
      await show(rows);
    } catch (error) {
      if (mine !== asked) return;
      current = false;
      if (notEditor(error)) closed.value = true;
      failure.value = failureNotice(error, items.value === null ? t("conceptPage.linkFailed") : t("conceptPage.reloadFailed"));
    }
  }

  /** Reads all again, or begins with the concept as `given`; whether it is as the server has it, once no reading is left to wait for. */
  async function reload(given?: Concept): Promise<boolean> {
    latest = read(given);
    let waited;
    do await (waited = latest);
    while (waited !== latest);
    return current;
  }

  /** A reading the reader asked for: its button goes, the keyboard to the heading. */
  async function retry(): Promise<void> {
    failure.value = null;
    await reload();
    await nextTick();
    if (focusIsFree()) focusAt(-1);
  }

  /**
   * The row is decided on. Unlike one of the review list it has its place still, with what it is linked to now, or
   * empty: read before the decision ends, so that nothing is offered on the row as it was.
   */
  async function remove(key: string): Promise<void> {
    decided.add(key);
    await reload();
  }

  /** Shows `row` as it is now; a reading under way has it as it was, and is dropped. What is chosen in it keeps it. */
  function hold(row: AlignmentReviewItem): void {
    asked += 1;
    items.value = (items.value ?? []).map((item) => (keyOf(item) === keyOf(row) ? row : item));
  }

  /** Nothing is chosen in the row any more: an empty one beside a link another made meanwhile goes. */
  function release(key: string): void {
    const row = items.value?.find((item) => keyOf(item) === key);
    const beside = items.value?.some((item) => item !== row && item.system === row?.system);
    if (row && !row.alignment && beside) void reload();
  }

  // the rows of another concept: nothing of the one before stays
  watch(id, () => {
    items.value = concept.value = failure.value = null;
    void reload();
  });

  const list = {
    items,
    concept,
    facts,
    failure,
    closed,
    has,
    focusOn,
    shut: () => void (closed.value = true),
    reload: () => reload(),
    begin: (found: Concept) => reload(found),
    retry,
    remove,
    hold,
    release,
  };
  return list satisfies DecisionList;
}
