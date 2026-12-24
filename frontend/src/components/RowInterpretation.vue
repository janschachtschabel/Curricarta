<script setup lang="ts">
/**
 * What was read of the row chosen in a document's tree (plan M3b H1; rowInterpretation.ts): a statement's
 * decompositions with their concepts (StatementDecompositions), or the concepts the row itself is linked to - a node's
 * title, a statement that names content (ConceptLinks). Read for this row alone, once it is chosen, and again as the
 * tree is: its wording may have changed, and what was read is outdated then.
 *
 * It lies beside the document: where the tree is closed to change, it is reviewed still, and says so. How an act went
 * is said in a region of its own; where the keyboard lost what it rested on, it goes to the section's heading.
 * From here it goes on to the next row still to be seen to (InterpretationNext), or hears that this one is gone.
 */
import { computed, nextTick, onMounted, onUnmounted, ref, toRef, useId, watch } from "vue";

import { isolate } from "@/bidi";
import ConceptLinks from "@/components/ConceptLinks.vue";
import ErrorState from "@/components/ErrorState.vue";
import InterpretationNext from "@/components/InterpretationNext.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import StatementDecompositions from "@/components/StatementDecompositions.vue";
import type { Row } from "@/documentTree";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { wayKind, wayStep } from "@/interpretationWay";
import { sayAnew } from "@/liveRegion";
import { statusOf } from "@/reviewStatus";
import { rowName } from "@/rowHeading";
import { hasOpen, readRow, rowActs, type RowReading } from "@/rowInterpretation";
import { useSectionReading } from "@/sectionReading";

const props = defineProps<{
  row: Row;
  documentId: string;
  /** Whether the tree itself is open to change. */
  editable: boolean;
  /** Told what did not succeed once another row was chosen, this section gone. */
  onLate?: (words: string) => void;
}>();
const emit = defineEmits<{ gone: [words: string] }>();

const headingId = useId();
const heading = ref<HTMLElement | null>(null);
const status = ref("");
/** What was done about the row so far: after each act, nothing may be left to see to. */
const acted = ref(0);
const { shown, failure, hidden, load, retry } = useSectionReading<RowReading>(
  () => readRow(props.documentId, props.row),
  t("interpretation.row.loadFailed"),
  heading,
);
let gone = false;
onUnmounted(() => (gone = true));
const acts = rowActs(toRef(props, "documentId"), {
  load,
  say: (words) => {
    status.value = sayAnew(status.value, words);
    acted.value += 1;
  },
  settle: async () => {
    await nextTick();
    if (!focusIsFree()) return false;
    heading.value?.focus();
    return true;
  },
  late: (what, problem) => {
    if (!gone) return false;
    props.onLate?.(t("interpretation.row.late", { row: isolate(rowName(props.row)), what, problem }));
    return true;
  },
});

const stored = computed(() => (props.row.kind === "node" ? props.row.node : props.row.statement));
const holder = computed(() => ({ kind: props.row.kind, id: stored.value.id }));
/** Whether a concept may be linked to the row itself: not to one rejected, nor to a node without a title. */
const linkable = computed(
  () =>
    !hidden.value &&
    statusOf(stored.value.review_status) !== "rejected" &&
    (props.row.kind === "statement" || Boolean(props.row.node.fields.original_title)),
);
const empty = computed(() => shown.value !== null && !shown.value.decompositions.length && !shown.value.links.length);
/** A statement decomposed takes its concepts at its decompositions; links of its own are shown still. */
const ownLinks = computed(() => shown.value !== null && (shown.value.links.length > 0 || (!shown.value.decompositions.length && linkable.value)));

onMounted(load);
// The tree read again: the row's object is another, its wording maybe too. Rejected itself, or shortened, it may have
// been the last to see to: asked where something was open here, or on the way through the document.
watch(
  () => props.row,
  async () => {
    const wanted = wayStep.value?.documentId === props.documentId || hasOpen(shown.value);
    await load();
    if (wanted) acted.value += 1;
  },
);
</script>

<template>
  <section class="row-interpretation" :aria-labelledby="headingId">
    <!-- tabindex -1: where the keyboard goes once what it rested on went -->
    <h3 :id="headingId" ref="heading" tabindex="-1">{{ t("interpretation.row.heading") }}</h3>
    <template v-if="!shown">
      <!-- no retry: none changes whose content it is -->
      <p v-if="hidden">{{ t("refusals.file_hidden") }}</p>
      <ErrorState
        v-else-if="failure"
        :message="failure.text"
        :reason="failure.reason"
        :explanation="failure.explanation"
        @retry="retry()"
      />
      <LoadingState v-else quiet :label="t('interpretation.row.loading')" />
    </template>
    <template v-else>
      <p v-if="empty">{{ t(`interpretation.row.none.${row.kind}`) }}</p>
      <p v-if="!editable && (!empty || linkable)" class="row-interpretation__note">{{ t("interpretation.row.beside") }}</p>
      <template v-if="shown.decompositions.length">
        <h4>{{ t("interpretation.decomposition.heading") }}</h4>
        <StatementDecompositions
          :decompositions="shown.decompositions"
          :labels="shown.labels"
          :document-id="documentId"
          :acts="acts"
        />
      </template>
      <template v-if="ownLinks">
        <h4>{{ t("interpretation.concepts.heading") }}</h4>
        <ConceptLinks
          :links="shown.links"
          :holder="holder"
          :document-id="documentId"
          :acts="acts"
          :mode="linkable ? 'edit' : 'read'"
        />
      </template>
    </template>
    <InterpretationNext v-if="!hidden" :document-id="documentId" :kind="wayKind(documentId)" :after="stored.id" :acted="acted"
      @gone="(words) => emit('gone', words)" />
    <!-- both in the page from the start, so each change of their text is read out -->
    <PartialState :notice="shown ? failure : null" :retry="!hidden" @retry="retry()" />
    <p class="visually-hidden" role="status" data-test="row-interpretation-status">{{ status }}</p>
  </section>
</template>

<style scoped>
.row-interpretation {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
}

.row-interpretation h3,
.row-interpretation h4,
.row-interpretation p {
  margin: 0;
}

.row-interpretation__note {
  color: var(--text-muted);
}
</style>
