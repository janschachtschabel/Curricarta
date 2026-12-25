<script setup lang="ts">
/** How a batch stands, at one look: a sentence, how far it is, how many of its sources are where. */
import { computed, ref } from "vue";

import type { BatchDetail, BatchItemState } from "@/api";
import { badgeOf, endsItself, farOf, stateText, waitsText } from "@/batchWords";
import { messages, t } from "@/i18n/de";

const props = defineProps<{ batch: BatchDetail }>();

const STATES = Object.keys(messages.batches.itemStates) as BatchItemState[];

const heading = ref<HTMLElement | null>(null);
defineExpose({ heading });

const present = computed(() => STATES.filter((state) => props.batch.counts[state] > 0));
const far = computed(() => farOf(props.batch));
const badge = computed(() => badgeOf(props.batch));
</script>

<template>
  <section class="standing" aria-labelledby="batch-standing">
    <!-- tabindex -1: where the keyboard goes once the button pressed is gone -->
    <h2 id="batch-standing" ref="heading" tabindex="-1">{{ t("batches.page.standing") }}</h2>
    <p>
      <span class="status-badge" :class="badge.tone" data-test="batch-state">{{ badge.words }}</span>
    </p>
    <p v-if="!endsItself(batch)">{{ stateText(batch) }}</p>
    <p v-if="batch.waits_for && batch.state !== 'preparing'">
      {{ waitsText(batch.waits_for, batch.counts.waiting) }}
      <template v-if="batch.waits_for.code === 'host_rests' && batch.mine">{{ t("batches.withoutResting") }}</template>
    </p>
    <p v-if="batch.state === 'running'">{{ t("batches.page.largeLater") }}</p>
    <div class="standing__far">
      <label for="batch-far">{{ far.words }}</label>
      <progress id="batch-far" :value="far.done" :max="far.total" />
    </div>
    <dl class="facts" data-test="counts">
      <div v-for="state in present" :key="state">
        <dt>{{ messages.batches.itemStates[state] }}</dt>
        <dd>{{ batch.counts[state] }}</dd>
      </div>
    </dl>
  </section>
</template>

<style scoped>
.standing {
  display: grid;
  gap: var(--space-1);
  margin-block-end: var(--space-4);
}

.standing h2,
.standing p {
  margin: 0;
}

.standing p {
  max-width: var(--reading-width);
}

.standing__far {
  display: grid;
  gap: var(--space-0);
  max-width: var(--reading-width);
}

.standing__far progress {
  inline-size: 100%;
  block-size: 0.75rem;
  accent-color: var(--accent);
}
</style>
