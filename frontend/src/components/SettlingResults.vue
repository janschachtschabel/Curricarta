<script setup lang="ts">
/** What a pass over many curricula came to (plan M4 A2; settlingPass.ts): how many are done, which stopped and why. */
import { ref } from "vue";
import { RouterLink } from "vue-router";

import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import { t } from "@/i18n/de";
import type { TakenIri } from "@/settlingFreeze";
import type { PassResult, RowResult } from "@/settlingPass";
import { titleOf } from "@/settlingWords";

defineProps<{ result: PassResult }>();
const emit = defineEmits<{ close: [] }>();

const heading = ref<HTMLElement | null>(null);
defineExpose({ focus: () => heading.value?.focus() });

const takenBy = ({ end }: RowResult): TakenIri | null => ("taken" in end && end.taken ? end.taken : null);
const isWarning = ({ stopped, why }: PassResult): boolean => stopped.length > 0 || why !== null;
</script>

<template>
  <section class="card settling-results" aria-labelledby="settling-results" data-test="results">
    <!-- tabindex -1: where the keyboard goes once what it rested on went with the pass -->
    <h2 id="settling-results" ref="heading" tabindex="-1">{{ t("settling.results.heading") }}</h2>
    <p><AppIcon v-if="isWarning(result)" name="warning" /> {{ t(`settling.results.${result.pass}`, { done: result.done, total: result.total }) }}</p>
    <p v-if="result.why === 'signedOut'">{{ t("settling.results.signedOut") }}</p>
    <p v-else-if="result.why === 'notEditor'">{{ t("settling.results.notEditor") }}</p>
    <p v-else-if="result.why === 'unknown'">{{ t("settling.results.lost") }}</p>
    <template v-if="result.stopped.length">
      <p>{{ t("settling.results.failed", { count: result.stopped.length }) }}</p>
      <ul>
        <li v-for="one in result.stopped" :key="one.row.id">
          <RouterLink :to="{ name: 'document', params: { id: one.row.id } }"><bdi>{{ titleOf(one.row) }}</bdi></RouterLink>
          <p v-if="one.end.end !== 'done'"><NoticeText :notice="one.end.notice" /></p>
          <p v-if="takenBy(one)">
            {{ t("settling.results.taken") }}
            <RouterLink v-if="takenBy(one)?.id" :to="{ name: 'document', params: { id: takenBy(one)?.id } }"><bdi>{{ titleOf({ title: takenBy(one)?.title ?? null }) }}</bdi></RouterLink>
            <bdi v-else>{{ takenBy(one)?.iri }}</bdi>
          </p>
        </li>
      </ul>
    </template>
    <p v-if="result.left">{{ t("settling.results.left", { count: result.left }) }}</p>
    <p v-if="result.done && isWarning(result)">{{ t("settling.results.stayed") }}</p>
    <button type="button" class="btn secondary btn-sm" @click="emit('close')">{{ t("settling.results.close") }}</button>
  </section>
</template>

<style scoped>
.settling-results {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  margin-block: var(--space-2) var(--space-3);
  overflow-wrap: anywhere;
}

.settling-results h2,
.settling-results p,
.settling-results ul {
  margin: 0;
  max-width: var(--reading-width);
}

.settling-results ul {
  display: grid;
  gap: var(--space-1);
  padding-inline-start: var(--space-3);
}
</style>
