<script setup lang="ts">
/**
 * Which system's alignments the review lists (plan M3d A3). Another one begins the list anew, and what is chosen in a
 * row goes with the row: while `shut` says why, the choice is closed. What came of a change is read out (`outcome`).
 */
import { computed } from "vue";

import type { AlignmentSystem } from "@/api";
import { SYSTEMS } from "@/alignmentPlace";
import { t } from "@/i18n/de";

defineProps<{
  /** Why no other can be chosen now; null: one can. */
  shut: string | null;
  /** What the list has of the system chosen; empty before a change, and until its list is read. */
  outcome: string;
}>();
const system = defineModel<AlignmentSystem | null>({ required: true });
const chosen = computed({
  get: () => system.value ?? "",
  set: (value) => (system.value = value || null),
});
</script>

<template>
  <div class="field alignment-filter">
    <label for="alignment-system">{{ t("alignments.filter.label") }}</label>
    <select id="alignment-system" v-model="chosen" class="form-select" aria-describedby="alignment-system-hint" :disabled="shut !== null">
      <option value="">{{ t("alignments.filter.all") }}</option>
      <option v-for="one in SYSTEMS" :key="one" :value="one">{{ t(`alignments.systems.${one}`) }}</option>
    </select>
    <!-- a line at all times: the list below does not move as a decision is sent -->
    <p id="alignment-system-hint" class="field__hint">{{ shut ?? t("alignments.filter.hint") }}</p>
    <!-- in the page from the start, so the first outcome is read out -->
    <p class="visually-hidden" role="status" data-test="filter-status">{{ outcome }}</p>
  </div>
</template>

<style scoped>
.alignment-filter {
  min-inline-size: 0;
  max-inline-size: var(--reading-width);
  margin-block-end: 0;
  overflow-wrap: anywhere;
}

.alignment-filter select {
  max-inline-size: 100%;
}
</style>
