// The rows an editor links a confirmed concept in, on its own page (plan M3d A2; ConceptAlignmentEditor.vue): one for
// each alignment, and an empty one for each system its class is aligned to and that has none. Read with the concept
// itself, which alone tells whether it still is one to link (backend app/api/concepts.py), and after each decision
// again. A row in which something is chosen stays, whatever another did meanwhile; only a concept that is confirmed
// no more takes all of them along.
import { nextTick, ref, shallowRef, watch, type Ref } from "vue";

import {
  getAlignmentRun,
  getConcept,
  listAlignments,
  type Alignment,
  type AlignmentSystem,
  type AuthoritySource,
  type Concept,
  type ConceptClass,
  type Introduction,
} from "@/api";
import type { DecisionList } from "@/alignmentDecisions";
import { notEditor, type RelationFacts } from "@/alignmentList";
import { SYSTEMS } from "@/alignmentPlace";
import { isEmptied, keyOf, useAlignmentRows, type AlignmentRow } from "@/alignmentRows";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";
import { statusOf } from "@/reviewStatus";

/** The systems a class is aligned to, as backend app/db/alignment_source.py has them. */
export const ALIGNED: Record<ConceptClass, readonly AlignmentSystem[]> = {
  content: ["wikidata", "gnd"],
  competency: ["esco"],
  area: [],
};
export const CONCEPT_ALIGNMENTS_ID = "concept-alignments";

/** The systems of which no data are loaded, so that no entry can be found; not known, none. */
async function readUnloaded(): Promise<ReadonlySet<AuthoritySource>> {
  const { sources } = await getAlignmentRun().catch(() => ({ sources: [] }));
  return new Set(sources.filter(({ version }) => version === null).map(({ source }) => source));
}

const isRejected = ({ review_status }: Alignment) => statusOf(review_status) === "rejected";

/** `kept`: whether something in the row of this key would go with it. */
export function useConceptAlignments(id: Ref<string>, kept: (key: string) => boolean = () => false) {
  const { items, focusAt, show, has, focusOn } = useAlignmentRows(CONCEPT_ALIGNMENTS_ID);
  /** As it was read last. */
  const concept = shallowRef<Concept | null>(null);
  const facts = shallowRef<RelationFacts>({ relations: [], labels: {} });
  const unloaded = shallowRef<ReadonlySet<AuthoritySource>>(new Set());
  /** The rows did not come, or are shown and may be old. */
  const failure = ref<Notice | null>(null);
  /** The account is no editor's (any more). */
  const closed = ref(false);
  /** Rows decided on or let go: nothing keeps them past the next reading. */
  const decided = new Set<string>();
  /** Rows are being shown as they were read: what goes from one with that was not let go by the reader. */
  let showing = false;
  let asked = 0;
  let current = false;
  let latest: Promise<void> = Promise.resolve();

  function rowsOf(found: Concept): AlignmentRow[] {
    if (found.state !== "confirmed") return [];
    const { id: own, revision, concept_class, label, qualifier, definition } = found;
    const rowOf = (system: AlignmentSystem, alignment: Alignment | null, introduction: Introduction | null = null): AlignmentRow => ({
      system,
      concept: { id: own, revision, concept_class, label, qualifier, definition },
      alignment,
      // not told of a concept's own alignments
      description: null,
      target_gone: alignment?.target_gone ?? false,
      introduction,
    });
    const read = found.alignments.map((alignment) => rowOf(alignment.system, alignment, found.introductions?.[alignment.id]));
    const named = new Set(read.map(keyOf));
    const before = items.value ?? [];
    return SYSTEMS.flatMap((system) => {
      const rows = read.filter((row) => row.system === system);
      // each that stays at the place it had; one that says its entry is there no more, until the reader lets it go
      for (const [at, row] of before.filter((one) => one.system === system).entries()) {
        const key = keyOf(row);
        if (named.has(key) || decided.has(key) || !(kept(key) || row.withdrawn)) continue;
        rows.splice(at, 0, { ...rowOf(system, row.alignment, row.introduction), withdrawn: row.alignment !== null && !isRejected(row.alignment) });
      }
      return rows.length || !ALIGNED[concept_class].includes(system) ? rows : [rowOf(system, null)];
    });
  }

  async function read(given?: Concept): Promise<void> {
    const mine = ++asked;
    try {
      const known = facts.value.relations.length > 0;
      const [found, { relations, labels }, missing] = await Promise.all([
        given ?? getConcept(id.value),
        known ? facts.value : listAlignments({ after: null, limit: 1, system: null }),
        known ? unloaded.value : readUnloaded(),
      ]);
      if (mine !== asked) return;
      current = true;
      failure.value = null;
      facts.value = { relations, labels };
      unloaded.value = missing;
      concept.value = found;
      const rows = rowsOf(found);
      decided.clear();
      showing = true;
      await show(rows);
      showing = false;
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
  function hold(row: AlignmentRow): void {
    asked += 1;
    items.value = (items.value ?? []).map((item) => (keyOf(item) === keyOf(row) ? row : item));
  }

  /** Something is chosen in the row, anew where it was decided on before. */
  const engage = (key: string) => void decided.delete(key);

  /**
   * Nothing is chosen in the row any more. One there for that alone goes: an empty one beside a link another made, one
   * whose entry is there no more. Not where that itself took the choice away, or the role went: then the row says why.
   */
  function release(key: string): void {
    const row = items.value?.find((item) => keyOf(item) === key);
    if (!row || showing || closed.value) return;
    const beside = items.value?.some((item) => item !== row && item.system === row.system);
    if (!(row.alignment ? isEmptied(row) : beside)) return;
    decided.add(key);
    // the keyboard first: it goes to the row's heading as the choice closes, and on from there
    void nextTick(() => reload());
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
    unloaded,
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
    engage,
    release,
  };
  return list satisfies DecisionList;
}
