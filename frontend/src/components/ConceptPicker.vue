<script setup lang="ts">
/**
 * A concept to choose by its name (plan M3b H1; SearchPicker). With a document, its own proposals are found too, each
 * named one. What to do with the concept is the caller's: while it is sent (`busy`) nothing more is taken, and where it
 * was refused (`problem`) what was typed stays.
 *
 * For a document, a content the search does not have is proposed by a button of its own, once the search has answered
 * (plan M3d A5): Enter in the field makes nothing. Those the words may mean (`named`) then stand in the list in place
 * of what was found, as long as the words do.
 */
import { computed, nextTick, ref, useId, watch } from "vue";

import { findConcepts, type ConceptClass, type ConceptHit } from "@/api";
import { isolate } from "@/bidi";
import SearchPicker from "@/components/SearchPicker.vue";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";
import type { Notice } from "@/notice";
import { MOST_FOUND, useWordSearch } from "@/wordSearch";

const props = defineProps<{
  conceptClass: Exclude<ConceptClass, "area">;
  /** The document whose own proposals are found beside everybody's concepts, and which may propose another. */
  documentId?: string;
  /** The name of the concept the one chosen goes in place of. */
  instead?: string;
  busy: boolean;
  problem: Notice | null;
  /** The concepts the label proposed last may mean, where it was refused for them. */
  named?: ConceptHit[] | null;
}>();
const emit = defineEmits<{ choose: [hit: ConceptHit]; propose: [label: string]; cancel: [] }>();

const words = ref("");
const { hits, searching, failure, ask } = useWordSearch(
  words,
  (asked) => findConcepts(asked, { documentId: props.documentId, conceptClass: props.conceptClass, limit: MOST_FOUND }),
  t("interpretation.picker.failed"),
);
const noteId = useId();
/** What a document may ask to have proposed: contents, where a competency comes about by itself; else nothing. */
const makes = computed(() => (props.documentId ? props.conceptClass : null));
const label = computed(() => words.value.trim());
/** What was proposed last. */
const proposed = ref("");
const meant = computed(() => (props.named?.length && proposed.value && label.value === proposed.value ? props.named : null));
const field = ref<{ focus: () => void } | null>(null);
const own = ref<HTMLElement | null>(null);

function propose(): void {
  if (props.busy) return;
  proposed.value = label.value;
  emit("propose", label.value);
}

/** Refused for others of the name: on it goes in the field, by the list's arrows or a qualifier typed. */
watch(
  () => props.named,
  async (named) => {
    await nextTick();
    if (named && document.activeElement === own.value) field.value?.focus();
  },
);

const status = computed(() => {
  if (props.busy) return t("interpretation.picker.saving");
  if (meant.value) return t("interpretation.picker.named", { count: meant.value.length });
  const count = hits.value?.length;
  if (count === undefined) return "";
  if (!count) return t(makes.value === "content" ? "interpretation.picker.foundNoneYet" : "interpretation.picker.foundNone");
  return t(count < MOST_FOUND ? "interpretation.picker.found" : "interpretation.picker.foundMost", { count });
});
</script>

<template>
  <SearchPicker
    ref="field"
    v-model="words"
    :label="instead ? t(`interpretation.picker.${conceptClass}Instead`, { name: isolate(instead) }) : t(`interpretation.picker.${conceptClass}`)"
    :list-label="t('interpretation.picker.list')"
    :hits="meant ?? hits"
    :status="status"
    :searching="searching"
    :failure="failure"
    :busy="busy"
    :problem="problem"
    :note="makes === 'competency' ? noteId : undefined"
    @choose="emit('choose', $event)"
    @cancel="emit('cancel')"
    @again="ask()"
  >
    <template #default="{ hit }">
      <bdi :lang="foreign(hit)">{{ conceptName(hit) }}</bdi>
      <span v-if="hit.broader" class="search-picker__fact">{{ t("interpretation.picker.broader", { label: hit.broader }) }}</span>
      <span v-if="!hit.confirmed" class="search-picker__fact">{{ t("interpretation.picker.proposal") }}</span>
    </template>
    <template #beside>
      <p v-if="makes === 'competency'" :id="noteId" class="search-picker__fact">{{ t("interpretation.picker.noCompetency") }}</p>
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button
        v-else-if="makes && hits"
        ref="own"
        type="button"
        class="btn btn-sm secondary concept-picker__propose"
        :aria-disabled="busy || undefined"
        @click="propose"
      >
        {{ t("interpretation.picker.propose", { label: isolate(label) }) }}
      </button>
    </template>
  </SearchPicker>
</template>

<style scoped>
/* What was typed wraps in it rather than widen the page. */
.concept-picker__propose {
  justify-self: start;
  max-inline-size: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
}
</style>
