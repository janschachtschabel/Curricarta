<script setup lang="ts">
/** The curricula held here of a sector other than school, by country alone (plan M4 A4): they have no school subject. */
import { computed } from "vue";

import type { Coverage } from "@/api";
import CoverageCellWords from "@/components/CoverageCellWords.vue";
import type { HoldingsFilters } from "@/holdingsFilters";
import { cellAt, countriesOf, countryName, lineAt } from "@/holdingsWords";

const props = defineProps<{ coverage: Coverage; filters: HoldingsFilters }>();

const cells = computed(() => countriesOf(props.coverage).map((region) => cellAt(lineAt(props.coverage, null), region)));
</script>

<template>
  <!-- role: list-style none takes it from a list in Safari -->
  <ul class="countries" role="list" data-test="countries">
    <li v-for="cell in cells" :key="cell.region">
      <strong>{{ countryName(cell.region) }}:</strong> <CoverageCellWords :cell="cell" :subject="null" :filters="filters" />
    </li>
  </ul>
</template>

<style scoped>
.countries {
  max-width: var(--reading-width);
  margin: 0;
  padding: 0;
  list-style: none;
}

.countries li {
  padding-block: var(--space-0);
  border-block-end: 1px solid var(--border);
}
</style>
