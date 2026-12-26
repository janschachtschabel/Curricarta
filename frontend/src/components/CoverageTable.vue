<script setup lang="ts">
/**
 * The curricula held here of schools, by subject and country (plan M4 A4; HoldingsView.vue): every cell in words, one
 * with something behind it the way there. Wide, it scrolls beside the subjects, which stay; on a narrow screen it is a
 * list for each subject, of the countries with something to tell, the others spoken of together.
 */
import { computed, ref } from "vue";

import type { Coverage } from "@/api";
import CoverageCellWords from "@/components/CoverageCellWords.vue";
import type { HoldingsFilters } from "@/holdingsFilters";
import { cellAt, countriesOf, countryName, leadsOn, linesOf, subjectName } from "@/holdingsWords";
import { t } from "@/i18n/de";
import { counted, figureText } from "@/numbers";
import { useOverflowing } from "@/overflowing";

const props = defineProps<{ coverage: Coverage; filters: HoldingsFilters }>();

const countries = computed(() => countriesOf(props.coverage));
const rows = computed(() =>
  linesOf(props.coverage).map((line) => ({ line, subject: line.subject ?? "", cells: countries.value.map((region) => cellAt(line, region)) })),
);

// The box is a tab stop only while it scrolls sideways (overflowing.ts)
const scroller = ref<HTMLElement | null>(null);
const overflowing = useOverflowing(scroller, () => props.coverage);
</script>

<template>
  <p v-if="overflowing" class="coverage__more">{{ t("holdings.goesOn") }}</p>
  <div ref="scroller" class="coverage__scroll" :tabindex="overflowing ? 0 : undefined" role="region" :aria-label="t('holdings.scrollLabel')">
    <!-- roles said outright: stacked on a narrow screen, display: block drops them in some engines -->
    <table role="table" class="coverage">
      <caption class="visually-hidden">{{ t("holdings.caption") }}</caption>
      <thead role="rowgroup" class="visually-hidden-medium">
        <tr role="row">
          <th role="columnheader" scope="col">{{ t("holdings.columns.subject") }}</th>
          <th role="columnheader" scope="col">{{ t("holdings.columns.total") }}</th>
          <th v-for="region in countries" :key="region" role="columnheader" scope="col">{{ countryName(region) }}</th>
        </tr>
      </thead>
      <tbody role="rowgroup">
        <tr v-for="{ line, subject, cells } in rows" :key="subject" role="row">
          <th role="rowheader" scope="row">{{ subjectName(subject) }}</th>
          <td role="cell" :data-label="t('holdings.columns.total')">{{ figureText(counted(line.here)) }}</td>
          <td v-for="cell in cells" :key="cell.region" role="cell" :data-label="countryName(cell.region)" :class="{ coverage__nothing: !leadsOn(cell) }">
            <CoverageCellWords :cell="cell" :subject="subject" :filters="filters" />
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <p class="coverage__rest">{{ t("holdings.restNarrow") }}</p>
</template>

<style scoped>
.coverage__more {
  margin: 0 0 var(--space-1);
  font-size: var(--step--1);
  color: var(--text-muted);
}

.coverage__scroll {
  overflow: auto;
  max-block-size: 80vh;
  /* what stays in view covers no cell the keyboard comes to */
  scroll-padding: 4rem var(--space-2) var(--space-2) 13rem;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface);
}

.coverage__scroll:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: 2px;
}

/* separate: collapsed borders do not move with a cell that stays */
.coverage {
  border-collapse: separate;
  border-spacing: 0;
  font-size: var(--step--1);
}

.coverage th,
.coverage td {
  padding: var(--space-1) var(--space-2);
  text-align: start;
  vertical-align: top;
  border-bottom: 1px solid var(--border);
}

.coverage td {
  min-inline-size: 8.5rem;
}

.coverage thead th {
  position: sticky;
  inset-block-start: 0;
  z-index: 1;
  font-weight: 600;
  background: var(--surface-subtle);
}

.coverage tbody th {
  font-weight: 600;
  background: var(--surface);
}

/* The subject stays beside whatever country is looked at. */
.coverage tbody th,
.coverage thead th:first-child {
  position: sticky;
  inset-inline-start: 0;
}

.coverage thead th:first-child {
  z-index: 2;
}

.coverage tbody tr:last-child > * {
  border-bottom: 0;
}

.coverage__rest {
  display: none;
}

/* Narrow, each subject is a block of its own: its name, then the countries with something to tell. */
@media (max-width: 50rem) {
  .coverage__scroll {
    max-block-size: none;
    scroll-padding: 0;
  }

  .coverage tr {
    display: block;
    padding-block: var(--space-1);
    border-block-end: 1px solid var(--border);
  }

  .coverage tbody th {
    display: block;
    position: static;
    padding-block: 0;
    border-bottom: 0;
    font-size: var(--step-0);
  }

  .coverage td {
    display: block;
    min-inline-size: 0;
    padding-block: 0;
    border-bottom: 0;
    overflow-wrap: anywhere;
  }

  .coverage td[data-label]::before {
    content: attr(data-label) ": ";
    font-weight: 600;
  }

  .coverage td.coverage__nothing {
    display: none;
  }

  .coverage__rest {
    display: block;
    margin: var(--space-1) 0 0;
    font-size: var(--step--1);
    color: var(--text-muted);
  }
}
</style>
