<script setup lang="ts">
/**
 * How a document's statements stand in its interpretation (plan M3b H1; interpretationWords.countLines): each count
 * that is not zero with what to do about it and, where it names rows, the way to the first of them
 * (InterpretationNext); and the way to the tree, where they are reviewed.
 */
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { Interpretation } from "@/api";
import InterpretationNext from "@/components/InterpretationNext.vue";
import { t } from "@/i18n/de";
import { countLines } from "@/interpretationWords";

const props = defineProps<{ found: Interpretation; documentId: string }>();

const lines = computed(() => countLines(props.found));
</script>

<template>
  <div v-if="lines.length" class="interpretation-counts" data-test="interpretation-counts">
    <ul :aria-label="t('interpretation.counts.label')">
      <li v-for="line in lines" :key="line.key">
        <span data-test="count">{{ line.text }}</span>
        <InterpretationNext v-if="line.next" :document-id="documentId" :kind="line.next" :after="null" />
      </li>
    </ul>
    <p>
      <RouterLink :to="{ name: 'documentTree', params: { id: documentId } }">{{ t("documents.page.treeLink") }}</RouterLink>
    </p>
  </div>
</template>

<style scoped>
.interpretation-counts {
  max-width: var(--reading-width);
}

.interpretation-counts ul {
  display: grid;
  gap: var(--space-0);
  margin: 0 0 var(--space-1);
  padding-inline-start: var(--space-3);
}

.interpretation-counts p {
  margin: 0 0 var(--space-2);
}
</style>
