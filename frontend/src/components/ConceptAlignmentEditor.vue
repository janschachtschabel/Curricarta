<script setup lang="ts">
/**
 * What a confirmed concept is linked to, for an editor to decide on (plan M3d A2; conceptAlignments.ts): the rows and
 * decisions of the review list (AlignmentItem, alignmentDecisions.ts), for every system the concept's class has, also
 * where nothing was proposed. Until the rows are there, and where the concept is confirmed no more, its links are
 * shown as to a reader. Asked about before the page is left: what is chosen and not saved, and a decision being sent
 * or taken back, or not known to be; not what was decided, which is shown here and can be changed here at any time.
 */
import { onMounted, ref, toRef, watch } from "vue";

import type { Concept } from "@/api";
import { useAlignmentDecisions } from "@/alignmentDecisions";
import { useAlignmentLeave } from "@/alignmentLeave";
import { keyOf, twinsOf } from "@/alignmentRows";
import AlignmentDecisions from "@/components/AlignmentDecisions.vue";
import AlignmentItem from "@/components/AlignmentItem.vue";
import AlignmentSaid from "@/components/AlignmentSaid.vue";
import ConceptAlignments from "@/components/ConceptAlignments.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import { useConceptAlignments } from "@/conceptAlignments";
import { t } from "@/i18n/de";

const props = defineProps<{ /** As the page read it. */ concept: Concept }>();
/** The concept was read again. */
const emit = defineEmits<{ read: [concept: Concept] }>();

const { holdsChoice, holdsSending, holdsUnsure, keeps, leaving, question, answer } = useAlignmentLeave({ decisions: () => decisions.value });
const list = useConceptAlignments(
  toRef(() => props.concept.id),
  keeps,
);
const { items, facts, unloaded, failure, closed } = list;
// nothing is counted here: each decision has the rows read again
const { decisions, said, revocable, paired, acts } = useAlignmentDecisions(list, () => undefined);
const saidHeight = ref(0);

function choosing(key: string, now: boolean): void {
  holdsChoice(key, now);
  if (now) list.engage(key);
  else list.release(key);
}

watch(list.concept, (found) => {
  if (found) emit("read", found);
});
onMounted(() => list.begin(props.concept));
</script>

<template>
  <div class="concept-alignment-editor" :style="{ '--said-height': `${saidHeight}px` }">
    <ConceptAlignments
      :alignments="concept.alignments"
      :introductions="concept.introductions"
      :labels="concept.labels"
      :esco="items?.some(({ system }) => system === 'esco')"
    >
      <template v-if="items?.length" #default>
        <AlignmentItem
          v-for="item in items"
          :key="keyOf(item)"
          :item="item"
          :facts="facts"
          :acts="acts"
          :twins="twinsOf(item, items)"
          :closed="closed"
          :closable="false"
          :named="false"
          :unloaded="unloaded.has(item.system)"
          @choosing="choosing(keyOf(item), $event)"
          @sending="holdsSending(keyOf(item), $event)"
          @unsure="holdsUnsure(keyOf(item), $event)"
        />
      </template>
    </ConceptAlignments>
    <LoadingState v-if="items === null && !failure" :label="t('conceptPage.linkLoading')" />
    <!-- in the page from the start, so a later failure is heard -->
    <PartialState :notice="failure" :retry="!closed" @retry="list.retry()" />
    <AlignmentDecisions v-if="decisions.length" :decisions="decisions" :labels="facts.labels" :acts="acts" :closed="closed" />
    <AlignmentSaid
      :said="said"
      :revocable="revocable"
      :paired="paired"
      :link="decisions.length > 0"
      :acts="acts"
      :closed="closed"
      @height="saidHeight = $event"
    />
    <ConfirmDialog
      v-if="leaving"
      :title="t('conceptReview.leave.title')"
      :message="question.message"
      :confirm-label="question.confirm"
      :cancel-label="t('conceptReview.leave.cancel')"
      @confirm="answer(true)"
      @cancel="answer(false)"
    />
  </div>
</template>

<style scoped>
.concept-alignment-editor {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  overflow-wrap: anywhere;
}

/* What the keyboard goes to is scrolled clear of the line at the viewport's end (WCAG 2.4.11), as high as that is. */
.concept-alignment-editor :deep(*) {
  scroll-margin-block-end: calc(var(--said-height, 0px) + var(--space-1));
}

/* there it stands in the page and covers nothing */
@media (max-height: 479.98px) {
  .concept-alignment-editor :deep(*) {
    scroll-margin-block-end: var(--space-1);
  }
}
</style>
