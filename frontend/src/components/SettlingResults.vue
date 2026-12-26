<script setup lang="ts">
/** What a pass over many curricula came to (plan M4 A2; settlingPass.ts): how many are done, which stopped and why. */
import { ref } from "vue";

import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import SettlingLink from "@/components/SettlingLink.vue";
import { messages, t } from "@/i18n/de";
import type { TakenIri } from "@/settlingFreeze";
import { resultText, type PassResult, type RowResult } from "@/settlingPass";
import { noteText, titleOf } from "@/settlingWords";

defineProps<{ result: PassResult }>();
const emit = defineEmits<{ close: [] }>();

const heading = ref<HTMLElement | null>(null);
defineExpose({ focus: () => heading.value?.focus() });

const takenBy = ({ end }: RowResult): TakenIri[] => ("taken" in end && end.taken ? [end.taken] : []);
const existsFor = ({ end }: RowResult): string => ("exists" in end && end.exists ? noteText({ kind: "exists", work: end.exists }) : "");
const savedOf = ({ end }: RowResult): string =>
  "saved" in end && end.saved ? t("settling.results.saved", { parts: end.saved.map((part) => messages.settling.parts[part]).join(", ") }) : "";
const isWarning = ({ stopped, why }: PassResult): boolean => stopped.length > 0 || why !== null;
</script>

<template>
  <section class="card settling-results" aria-labelledby="settling-results" data-test="results">
    <!-- tabindex -1: where the keyboard goes once what it rested on went with the pass -->
    <h2 id="settling-results" ref="heading" tabindex="-1">{{ t("settling.results.heading") }}</h2>
    <p><AppIcon v-if="isWarning(result)" name="warning" /> {{ resultText(result) }}</p>
    <p v-if="result.why === 'signedOut'">{{ t("settling.results.signedOut") }}</p>
    <p v-else-if="result.why === 'notEditor'">{{ t("settling.results.notEditor") }}</p>
    <p v-else-if="result.why === 'unknown'">{{ t("settling.results.lost") }}</p>
    <template v-if="result.stopped.length">
      <p>{{ t("settling.results.failed", { count: result.stopped.length }) }}</p>
      <ul>
        <li v-for="one in result.stopped" :key="one.row.id">
          <SettlingLink :id="one.row.id">{{ titleOf(one.row) }}</SettlingLink>
          <p v-if="one.end.end !== 'done'"><NoticeText :notice="one.end.notice" /></p>
          <p v-if="savedOf(one)">{{ savedOf(one) }}</p>
          <p v-if="existsFor(one)">{{ existsFor(one) }}</p>
          <p v-for="taken in takenBy(one)" :key="taken.iri">
            <template v-if="taken.id">{{ t("settling.results.taken") }} <SettlingLink :id="taken.id">{{ titleOf(taken) }}</SettlingLink></template>
            <template v-else-if="taken.otherWork">{{ t("settling.results.otherWork") }}</template>
            <template v-else>{{ t("settling.results.takenIri") }} <bdi>{{ taken.iri }}</bdi></template>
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
