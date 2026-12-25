<script setup lang="ts">
/**
 * A concept to choose by its name (plan M3b H1; SearchPicker). With a document, its own proposals are found too, each
 * named one. What to do with the concept is the caller's: while it is sent (`busy`) nothing more is taken, and where it
 * was refused (`problem`) what was typed stays.
 */
import { computed, ref } from "vue";

import { findConcepts, type ConceptClass, type ConceptHit } from "@/api";
import SearchPicker from "@/components/SearchPicker.vue";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";
import type { Notice } from "@/notice";
import { MOST_FOUND, useWordSearch } from "@/wordSearch";

const props = defineProps<{
  conceptClass: Exclude<ConceptClass, "area">;
  /** The document whose own proposals are found beside everybody's concepts. */
  documentId?: string;
  busy: boolean;
  problem: Notice | null;
}>();
const emit = defineEmits<{ choose: [hit: ConceptHit]; cancel: [] }>();

const words = ref("");
const { hits, searching, failure, ask } = useWordSearch(
  words,
  (asked) => findConcepts(asked, { documentId: props.documentId, conceptClass: props.conceptClass, limit: MOST_FOUND }),
  t("interpretation.picker.failed"),
);
const status = computed(() => {
  if (props.busy) return t("interpretation.picker.saving");
  const count = hits.value?.length;
  if (count === undefined) return "";
  if (!count) return t("interpretation.picker.foundNone");
  return t(count < MOST_FOUND ? "interpretation.picker.found" : "interpretation.picker.foundMost", { count });
});
</script>

<template>
  <SearchPicker
    v-slot="{ hit }"
    v-model="words"
    :label="t(`interpretation.picker.${conceptClass}`)"
    :list-label="t('interpretation.picker.list')"
    :hits="hits"
    :status="status"
    :searching="searching"
    :failure="failure"
    :busy="busy"
    :problem="problem"
    @choose="emit('choose', $event)"
    @cancel="emit('cancel')"
    @again="ask()"
  >
    <bdi :lang="foreign(hit)">{{ conceptName(hit) }}</bdi>
    <span v-if="hit.broader" class="search-picker__fact">{{ t("interpretation.picker.broader", { label: hit.broader }) }}</span>
    <span v-if="!hit.confirmed" class="search-picker__fact">{{ t("interpretation.picker.proposal") }}</span>
  </SearchPicker>
</template>
