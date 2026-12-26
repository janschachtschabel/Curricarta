<script setup lang="ts">
/**
 * The curricula an account may read, as a table (plan M4v A5; DocumentsView): each by its title, the way to its page,
 * with its Land, sector, edition and revision, and what took its place. How it stands - frozen when, or a draft, and whether it is published - is said
 * where one of them is the reader's to change; among those another's is said to be published, no more. How many of all
 * there are it shows stands below, with the way to the next page. Drawn as the register is (SourceTable): scrolled
 * where it is too wide, stacked on a narrow screen.
 */
import { computed, ref } from "vue";
import { RouterLink } from "vue-router";

import type { CurriculumDocument } from "@/api";
import { LOCALE, messages, momentFormat, t } from "@/i18n/de";
import { outdatedTexts } from "@/outdatedWords";
import { useOverflowing } from "@/overflowing";
import { word } from "@/registerWords";

const props = defineProps<{ entries: CurriculumDocument[]; total: number; loadingMore?: boolean }>();
const emit = defineEmits<{ more: []; /** Gone to the page of this one. */ leave: [id: string] }>();

/** Opened in a tab or window of its own, the list is not left. */
function leave(event: MouseEvent, id: string): void {
  if (!(event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)) emit("leave", id);
}

const body = ref<HTMLTableSectionElement | null>(null);
/** The row at `index`, as drawn: where the keyboard goes after "Weitere laden". */
defineExpose({ row: (index: number): HTMLTableRowElement | undefined => body.value?.rows[index] });

// The box is a tab stop only while it scrolls sideways (overflowing.ts), measured again as the entries change too
const scroller = ref<HTMLElement | null>(null);
const overflowing = useOverflowing(scroller, () => props.entries);

const dateFormat = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium" });
const day = (value: string) => dateFormat.format(new Date(value));

function nameOf(one: CurriculumDocument): string {
  return one.title || t("documents.list.untitled", { made: momentFormat.format(new Date(one.created_at)) });
}

function regionsOf(one: CurriculumDocument): string {
  const land = (code: string) => word(messages.sources.countries, code);
  if (one.regions.length) return one.regions.map(land).join(", ");
  // the filter and the holdings take it by its work's
  return one.work?.region ? t("curricula.regionOfWork", { region: land(one.work.region) }) : t("curricula.none");
}

/** Whether it could stand otherwise by what the reader does. */
const isTheirs = (one: CurriculumDocument) => one.own || one.may_edit;
const states = computed(() => props.entries.some(isTheirs));
</script>

<template>
  <div class="curricula">
    <!-- Named, and focusable while the table scrolls sideways: a keyboard can only scroll what it can reach -->
    <div ref="scroller" class="curricula__scroll" :tabindex="overflowing ? 0 : undefined" role="region" :aria-label="t('curricula.scrollLabel')">
      <!-- roles said outright: stacked on a narrow screen, display: block drops them in some engines -->
      <table role="table" class="curricula__table">
        <caption class="visually-hidden">{{ t("curricula.heading") }}</caption>
        <thead role="rowgroup" class="visually-hidden-medium">
          <tr role="row">
            <th role="columnheader" scope="col">{{ t("curricula.columns.title") }}</th>
            <th role="columnheader" scope="col">{{ t("curricula.columns.region") }}</th>
            <th role="columnheader" scope="col">{{ t("documents.page.facts.sector") }}</th>
            <th role="columnheader" scope="col">{{ t("curricula.columns.edition") }}</th>
            <th v-if="states" role="columnheader" scope="col">{{ t("curricula.columns.state") }}</th>
          </tr>
        </thead>
        <tbody ref="body" role="rowgroup">
          <!-- tabindex -1: a target for the focus after "Weitere laden", outside the tab order -->
          <tr v-for="one in entries" :key="one.id" role="row" tabindex="-1">
            <td role="cell">
              <RouterLink class="curricula__title" :to="{ name: 'document', params: { id: one.id } }" @click="leave($event, one.id)"><bdi>{{ nameOf(one) }}</bdi></RouterLink>
            </td>
            <td role="cell" :data-label="t('curricula.columns.region')">{{ regionsOf(one) }}</td>
            <td role="cell" :data-label="t('documents.page.facts.sector')">{{ word(messages.documents.sectors, one.sector) }}</td>
            <td role="cell" :data-label="t('curricula.columns.edition')">
              <bdi>{{ one.edition || t("curricula.none") }}</bdi><template v-if="one.revision > 1">{{ t("curricula.editionRevision", { revision: one.revision }) }}</template>
              <template v-for="how in outdatedTexts(one)" :key="how">{{ " " }}<span class="status-badge neutral curricula__outdated">{{ how }}</span></template>
            </td>
            <td v-if="states" role="cell" :data-label="t('curricula.columns.state')">
              <template v-if="isTheirs(one)">
                {{ one.frozen_at ? t("curricula.frozen", { date: day(one.frozen_at) }) : t("curricula.draft") }}
              </template>
              <span class="status-badge" :class="one.published_at ? 'success' : 'neutral'" data-test="published">
                {{ one.published_at ? t("curricula.published") : t("curricula.unpublished") }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="curricula__foot">
      <!-- a status: "Weitere laden" is heard to have worked -->
      <p class="curricula__count" role="status">{{ t("curricula.shown", { shown: entries.length, total }) }}</p>
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button
        v-if="entries.length < total"
        data-test="more"
        type="button"
        class="btn secondary btn-sm"
        :aria-disabled="loadingMore || undefined"
        @click="$emit('more')"
      >
        {{ t("sources.register.more") }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.curricula__scroll {
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface);
}

.curricula__scroll:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: 2px;
}

.curricula__table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--step--1);
}

.curricula__table th,
.curricula__table td {
  padding: var(--space-1) var(--space-2);
  text-align: start;
  vertical-align: top;
  border-bottom: 1px solid var(--border);
  /* not "anywhere": a column would shrink below its longest word, the box beside scrolls instead */
  overflow-wrap: break-word;
}

.curricula__table th {
  font-weight: 600;
  white-space: nowrap;
  background: var(--surface-subtle);
}

.curricula__table tbody tr:last-child td {
  border-bottom: 0;
}

.curricula__table tbody tr:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: -3px;
}

/* A target of 24 px of its own (WCAG 2.5.8), not by the rows' spacing alone. */
.curricula__title {
  display: block;
  padding-block: calc(var(--space-0) / 2);
  min-inline-size: 12rem;
  font-weight: 500;
}

/* A sentence rather than a word: it wraps, or the column would keep its whole length. */
.curricula__outdated {
  white-space: normal;
}

/* Narrow, a curriculum is read as a block: its title, then each fact named by its column. From 50rem on already: beside
   five columns the last, how it stands, was cut off, and nothing said that the box scrolls. */
@media (max-width: 50rem) {
  /* fixed: the longest word breaks rather than widen every row */
  .curricula__table {
    table-layout: fixed;
  }

  .curricula__table tr {
    display: block;
    padding-block: var(--space-1);
    border-block-end: 1px solid var(--border);
  }

  .curricula__table td {
    display: block;
    padding-block: 0;
    border-bottom: 0;
  }

  .curricula__table td[data-label]::before {
    content: attr(data-label) ": ";
    font-weight: 600;
  }

  .curricula__title {
    min-inline-size: 0;
  }
}

.curricula__foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
  margin-block-start: var(--space-1);
}

.curricula__count {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--step--1);
}
</style>
