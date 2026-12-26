<script setup lang="ts">
/**
 * One cell of the holdings (plan M4 A4): what lies here, in words, as the way to its list where there is something to
 * see. Read by itself - in a list of links -, the link names what it is of.
 */
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { CoverageCell } from "@/api";
import { queryOf, type HoldingsFilters, type Place } from "@/holdingsFilters";
import { cellText, leadsOn, placeName } from "@/holdingsWords";
import { t } from "@/i18n/de";

const props = defineProps<{ cell: CoverageCell; subject: string | null; filters: HoldingsFilters }>();

const place = computed<Place>(() => ({ subject: props.subject, region: props.cell.region }));
const words = computed(() => cellText(props.cell));
</script>

<template>
  <!-- aria-current: by the path alone the router's link would call every cell the page one is on -->
  <RouterLink
    v-if="leadsOn(cell)"
    class="holding"
    :class="{ 'holding--here': cell.here }"
    :to="{ name: 'holdings', query: queryOf(filters, place) }"
    :aria-label="t('holdings.cell.of', { place: placeName(place, filters), words })"
    :aria-current="undefined"
    :data-place="`${subject ?? ''}/${cell.region}`"
  >{{ words }}</RouterLink>
  <span v-else class="holding holding--nothing">{{ words }}</span>
</template>

<style scoped>
/* A target of 24 px of its own (WCAG 2.5.8). The colour comes beside the words, which say it all. */
.holding {
  display: inline-block;
  padding-block: calc(var(--space-0) / 2);
}

.holding--here {
  font-weight: 600;
}

.holding--nothing {
  color: var(--text-muted);
}
</style>
