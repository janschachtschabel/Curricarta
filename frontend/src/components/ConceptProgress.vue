<script setup lang="ts">
/**
 * How far a merge or its undoing is (plan M3b H2; conceptRuns.ts): shown at each step, read out at about every tenth
 * part. Its live region is in the page before the run begins, or the start would not be heard.
 */
import { computed } from "vue";

import type { Run } from "@/conceptRuns";
import { t } from "@/i18n/de";

const PARTS = 10;

const props = defineProps<{ run: Run | null }>();

const words = (done: number): string => {
  if (!props.run || props.run.total < 2) return "";
  return t(`conceptReview.progress.${props.run.kind}`, { done, total: props.run.total });
};
const heard = computed(() => {
  const { done, total } = props.run ?? { done: 0, total: 1 };
  if (done === total) return ""; // the end is said by what was done
  const part = Math.floor((done * PARTS) / total);
  return words(Math.ceil((part * total) / PARTS));
});
</script>

<template>
  <div class="concept-progress">
    <p v-if="run && run.total > 1" class="concept-progress__shown" data-test="progress" aria-hidden="true">{{ words(run.done) }}</p>
    <p class="visually-hidden" role="status" data-test="progress-said">{{ heard }}</p>
  </div>
</template>

<style scoped>
/* no box of its own: at rest it takes no room, nor a gap, where it stands */
.concept-progress {
  display: contents;
}

.concept-progress__shown {
  margin: 0;
}
</style>
