// What a form of a concept's fields holds (plan M3b H2; ConceptGroupItem.vue, ConceptEditor.vue): it starts from the
// concept as it stands, follows that while nothing is typed, and keeps what was typed when it is read again.
import { computed, onBeforeUnmount, ref, watch, type Ref } from "vue";

import type { ConceptFields, ProposalGroup } from "@/api";
import type { Refused } from "@/conceptRefusals";
import { useFieldFaults } from "@/fieldFaults";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";

export const FIELDS = ["label", "qualifier", "granularity"] as const satisfies readonly (keyof ConceptFields)[];
/** In place of a granularity where the proposals differ and none is chosen. */
export const UNDECIDED = "?";
export type Field = (typeof FIELDS)[number];

/** What a proposed concept starts from: its oldest proposal; a granularity they differ in is asked for. */
export function fieldsOf({ label, proposals }: ProposalGroup): ConceptFields {
  const [{ qualifier, granularity }] = proposals;
  return { label, qualifier, granularity: proposals.every((one) => one.granularity === granularity) ? granularity : UNDECIDED };
}

/**
 * `start` reads the concept as it stands; `prefix` begins the controls' ids; `told` hears whether something is unsaved;
 * `show` brings the fields into the page, before a problem is said at one.
 */
export function useConceptDraft(
  prefix: string,
  start: () => ConceptFields,
  submit: Ref<HTMLElement | null>,
  told: (dirty: boolean) => void,
  show: () => void = () => undefined,
) {
  const draft = ref<ConceptFields>({ ...start() });
  let before = start();
  const status = ref("");

  const { faults, faultsAt, clear } = useFieldFaults<Field>({
    control: (field) => `${prefix}-${field}`,
    submit,
    say: (field, problem) => {
      status.value = sayAnew(status.value, t("forms.fieldProblem", { field: t(`conceptReview.fields.${field}`), problem }));
    },
  });

  /** The fields that differ from the concept as it stands. */
  const changes = computed(() => {
    const now = start();
    const changed: Partial<ConceptFields> = Object.fromEntries(
      FIELDS.filter((field) => draft.value[field] !== now[field]).map((field) => [field, draft.value[field]]),
    );
    return changed;
  });
  const dirty = computed(() => Object.keys(changes.value).length > 0);

  // each field not touched takes the new value, each other keeps what was typed
  watch(start, (now) => {
    const was = before;
    before = now;
    draft.value = Object.fromEntries(FIELDS.map((field) => [field, draft.value[field] === was[field] ? now[field] : draft.value[field]])) as unknown as ConceptFields;
  });
  watch(dirty, told);
  onBeforeUnmount(() => told(false));

  function problemsAt(found: [Field, string][]): void {
    show();
    void faultsAt(found);
  }

  /** Whether the fields may be sent; an empty label and an open choice are said at their fields. */
  function ready(): boolean {
    clear();
    const found: [Field, string][] = [];
    if (!draft.value.label.trim()) found.push(["label", t("documents.tree.problems.required")]);
    if (draft.value.granularity === UNDECIDED) found.push(["granularity", t("conceptReview.fields.granularityOpen")]);
    if (found.length) problemsAt(found);
    return !found.length;
  }

  /** Says a refusal at its field; whether it was one's. */
  function atField({ field, notice }: Refused): boolean {
    const known = FIELDS.find((one) => one === field);
    if (known) problemsAt([[known, notice.text]]);
    return known !== undefined;
  }

  return { draft, changes, dirty, faults, status, ready, atField };
}
