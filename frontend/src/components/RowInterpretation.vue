<script setup lang="ts">
/**
 * What was read of the row chosen in a document's tree (plan M3b H1; rowInterpretation.ts): a statement's
 * decompositions with their concepts (StatementDecompositions), or the concepts the row itself is linked to - a node's
 * title, a statement that names content (ConceptLinks). Read for this row alone, once it is chosen, and again as the
 * tree is: its wording may have changed, and what was read is outdated then.
 *
 * It lies beside the document: where the tree is closed to change, it is reviewed still, and says so. How an act went
 * is said in a region of its own; where the keyboard lost what it rested on, it goes to the section's heading.
 * What stands open of it, more than one, may be confirmed at once. From here it goes on to the next row still to be seen
 * to (InterpretationNext), or hears that this one is gone. Who comes by that way arrives here (treeJumps.ts), the row's
 * form out of sight: the section names the row by its own words, and its place on the way. Who only reads the document
 * (`reader`) is told what is confirmed of it, and reviews nothing.
 */
import { computed, nextTick, onMounted, onUnmounted, ref, toRef, useId, watch } from "vue";

import { ApiError } from "@/api";
import { isolate } from "@/bidi";
import AppIcon from "@/components/AppIcon.vue";
import ConceptLinks from "@/components/ConceptLinks.vue";
import ErrorState from "@/components/ErrorState.vue";
import InterpretationNext from "@/components/InterpretationNext.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import PartialState from "@/components/PartialState.vue";
import StatementDecompositions from "@/components/StatementDecompositions.vue";
import type { Row } from "@/documentTree";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { quoted } from "@/interpretationWords";
import { hereBy, placeWords, wayKind, wayStep } from "@/interpretationWay";
import { sayAnew } from "@/liveRegion";
import type { Notice } from "@/notice";
import { statusOf } from "@/reviewStatus";
import { rowName } from "@/rowHeading";
import { linkIn, openItems, readRow, rowActs, type RowReading } from "@/rowInterpretation";
import { useSectionReading } from "@/sectionReading";
import { INTERPRETATION_ID } from "@/treeJumps";
import { isWithheld } from "@/treeRowWords";

const props = defineProps<{
  row: Row;
  documentId: string;
  /** Whether the tree itself is open to change. */
  editable: boolean;
  /** The caller may read the document, not edit it. */
  reader?: boolean;
  /** Told what did not succeed once another row was chosen, this section gone. */
  onLate?: (words: string) => void;
}>();
const emit = defineEmits<{ gone: [words: string]; /** The document itself is no longer the caller's to read. */ lost: [] }>();

const rowId = useId();
const onward = ref<InstanceType<typeof InterpretationNext> | null>(null);
const heading = ref<HTMLElement | null>(null);
const status = ref("");
/** What was done about the row so far: after each act, nothing may be left to see to. */
const acted = ref(0);
const { shown, failure, hidden, load, retry } = useSectionReading<RowReading>(
  async () => {
    try {
      return await readRow(props.documentId, props.row);
    } catch (error) {
      if (error instanceof ApiError && error.code === "no_document") emit("lost");
      throw error;
    }
  },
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
  linked: (id) => linkIn(shown.value, id),
  settle: async (goOn = false) => {
    await nextTick();
    if (!focusIsFree()) return false;
    (goOn ? onward : heading).value?.focus();
    return true;
  },
  late: (what, problem) => {
    if (!gone) return false;
    props.onLate?.(t("interpretation.row.late", { row: isolate(rowName(props.row)), what, problem }));
    return true;
  },
});

/** The row by its own words, in quotation marks; what stands in place of words withheld is no quotation. */
const named = computed(() => (isWithheld(props.row) ? rowName(props.row) : quoted(rowName(props.row))));
const stored = computed(() => (props.row.kind === "node" ? props.row.node : props.row.statement));
const holder = computed(() => ({ kind: props.row.kind, id: stored.value.id }));
/** Whether a concept may be linked to the row itself: not to one rejected, nor to a node without a title. */
const linkable = computed(
  () =>
    !hidden.value &&
    !props.reader &&
    statusOf(stored.value.review_status) !== "rejected" &&
    (props.row.kind === "statement" || Boolean(props.row.node.fields.original_title)),
);
const empty = computed(() => shown.value !== null && !shown.value.decompositions.length && !shown.value.links.length);
/** A statement decomposed takes its concepts at its decompositions; links of its own are shown still. */
const ownLinks = computed(() => shown.value !== null && (shown.value.links.length > 0 || (!shown.value.decompositions.length && linkable.value)));

const place = computed(() => (hereBy.value?.documentId === props.documentId && hereBy.value.key === props.row.key ? placeWords(hereBy.value) : ""));
/** What stands open, to be confirmed at once where it is more than one. */
const open = computed(() => (hidden.value || props.reader ? [] : openItems(shown.value)));
const confirming = ref(false);
const problem = ref<Notice | null>(null);

async function confirmAll(): Promise<void> {
  if (confirming.value) return;
  confirming.value = true;
  problem.value = null;
  problem.value = await acts.confirmAll(open.value);
  confirming.value = false;
}

onMounted(load);
// The tree read again: the row's object is another, its wording maybe too. Rejected itself, or shortened, it may have
// been the last to see to: asked where something was open here, or on the way through the document.
watch(
  () => props.row,
  async () => {
    const wanted = wayStep.value?.documentId === props.documentId || open.value.length > 0;
    await load();
    if (wanted) acted.value += 1;
  },
);
</script>

<template>
  <section class="row-interpretation" :aria-labelledby="INTERPRETATION_ID">
    <!-- tabindex -1: where the way through the document arrives, and the keyboard goes once what it rested on went -->
    <h3 :id="INTERPRETATION_ID" ref="heading" tabindex="-1" :aria-describedby="rowId">{{ t("interpretation.row.heading") }}</h3>
    <p v-if="place" class="row-interpretation__note" data-test="row-interpretation-place">{{ place }}</p>
    <p :id="rowId" class="row-interpretation__row" data-test="row-interpretation-row">{{ named }}</p>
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
      <p v-if="empty">{{ reader ? t("interpretation.row.noneConfirmed") : t(`interpretation.row.none.${row.kind}`) }}</p>
      <p v-if="!editable && !reader && (!empty || linkable)" class="row-interpretation__note">{{ t("interpretation.row.beside") }}</p>
      <template v-if="shown.decompositions.length">
        <h4>{{ t("interpretation.decomposition.heading") }}</h4>
        <StatementDecompositions
          :decompositions="shown.decompositions"
          :labels="shown.labels"
          :document-id="documentId"
          :acts="acts"
          :reader="reader"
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
    <p v-if="problem" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
    <div v-if="!reader" class="row-interpretation__onward">
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button v-if="open.length > 1" type="button" class="btn secondary btn-sm" :aria-disabled="confirming || undefined" @click="confirmAll">
        {{ t("interpretation.row.confirmAll") }}
      </button>
      <InterpretationNext v-if="!hidden" ref="onward" :document-id="documentId" :kind="wayKind(documentId)" :after="stored.id" :acted="acted"
        @gone="(words) => emit('gone', words)" />
    </div>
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

.row-interpretation__row {
  overflow-wrap: anywhere;
}

.row-interpretation__onward {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-0) var(--space-1);
}

.row-interpretation__note {
  color: var(--text-muted);
}
</style>
