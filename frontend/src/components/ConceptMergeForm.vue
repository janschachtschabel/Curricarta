<script setup lang="ts">
/**
 * The confirmed concept to merge into (plan M3b H2): searched and chosen (ConceptPicker), shown, and merged into on
 * the next press. What is merged is the caller's; while it is (`busy`) nothing more is taken, and letting go stops it.
 */
import { nextTick, ref } from "vue";

import type { ConceptClass } from "@/api";
import ConceptPicker from "@/components/ConceptPicker.vue";
import type { ConceptTarget } from "@/conceptRefusals";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";

defineProps<{ conceptClass: Exclude<ConceptClass, "area">; busy: boolean }>();
const emit = defineEmits<{ merge: [target: ConceptTarget]; cancel: [] }>();

const target = ref<ConceptTarget | null>(null);
const submit = ref<HTMLElement | null>(null);

/** The search went with the choice: the keyboard goes on to the button that merges. */
async function choose(chosen: ConceptTarget): Promise<void> {
  target.value = chosen;
  await nextTick();
  submit.value?.focus();
}

defineExpose({ /** Back to the search: what was chosen takes nothing more. */ anew: () => (target.value = null) });
</script>

<template>
  <div class="concept-merge">
    <p class="field__hint">{{ t("conceptReview.merge.hint") }}</p>
    <ConceptPicker v-if="!target" :concept-class="conceptClass" :busy="false" :problem="null" @choose="choose" @cancel="emit('cancel')" />
    <template v-else>
      <p>
        {{ t("conceptReview.merge.chosen") }} <bdi class="concept-merge__name" :lang="foreign(target)">{{ conceptName(target) }}</bdi>
      </p>
      <div class="concept-merge__actions">
        <button ref="submit" type="button" class="btn btn-sm primary" :aria-disabled="busy || undefined" @click="!busy && emit('merge', target)">
          {{ t("conceptReview.merge.submit") }}
        </button>
        <button type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" @click="!busy && (target = null)">
          {{ t("conceptReview.merge.again") }}
        </button>
        <button type="button" class="btn btn-sm secondary" @click="emit('cancel')">{{ t("conceptReview.merge.cancel") }}</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.concept-merge {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
  max-inline-size: var(--reading-width);
}

.concept-merge p {
  margin: 0;
  overflow-wrap: anywhere;
}

.concept-merge__name {
  font-weight: 600;
}

.concept-merge__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}
</style>
