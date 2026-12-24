<script setup lang="ts">
/** What the entry is to the concept (plan M3c D4), chosen among the relations the server takes, by their words. */
import { useId } from "vue";

import type { RelationFacts } from "@/alignmentList";
import { t } from "@/i18n/de";

defineProps<{ facts: RelationFacts }>();
const relation = defineModel<string>({ required: true });
const id = useId();
</script>

<template>
  <div class="field alignment-relation">
    <label :for="id">{{ t("alignments.item.relation") }}</label>
    <select :id="id" v-model="relation">
      <option v-for="iri in facts.relations" :key="iri" :value="iri">{{ facts.labels[iri] ?? iri }}</option>
    </select>
  </div>
</template>

<style scoped>
.alignment-relation {
  min-inline-size: 0;
}

.alignment-relation select {
  max-inline-size: 100%;
}
</style>
