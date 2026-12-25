<script setup lang="ts">
/**
 * The register's entries as a table: what each is, where it comes from, how
 * far the register has come with it and on what terms it may be used - and how
 * many of all there are it shows, with the way to the next page.
 */
import { computed, ref } from "vue";
import { RouterLink } from "vue-router";

import type { RegisterStatus, SourceEntry } from "@/api";
import { LOCALE, messages, t } from "@/i18n/de";
import { useOverflowing } from "@/overflowing";
import { readableAddress } from "@/readableAddress";
import { entryName, word } from "@/registerWords";

const props = defineProps<{
  entries: SourceEntry[];
  total: number;
  loadingMore?: boolean;
  /** The entries picked for a batch, by their ids; without, none is to be picked. */
  chosen?: ReadonlyMap<string, SourceEntry>;
}>();
const emit = defineEmits<{ more: []; choose: [entries: SourceEntry[], picked: boolean] }>();

const body = ref<HTMLTableSectionElement | null>(null);

/**
 * The row at `index`, as drawn: after "Weitere laden" the page hands the focus to the first new
 * entry, where reading goes on - the button may have gone, and with it the focus.
 */
function row(index: number): HTMLTableRowElement | undefined {
  // the body's own rows: refs in a v-for keep no order
  return body.value?.rows[index];
}

defineExpose({ row });

// The box is a tab stop only while it scrolls sideways (overflowing.ts), measured again as the entries change too
const scroller = ref<HTMLElement | null>(null);
const overflowing = useOverflowing(scroller, () => props.entries);

// The pill by what the state means (style.css, .status-badge); the word in it carries the meaning
const TONE: Record<RegisterStatus, string> = {
  unchecked: "neutral",
  reachable: "warning",
  unreachable: "error",
  acquired: "success",
};

const picked = computed(() => props.entries.filter(({ id }) => props.chosen?.has(id)).length);
const pickedBy = (event: Event) => (event.target as HTMLInputElement).checked;

const dateFormat = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium" });
</script>

<template>
  <div class="register">
    <!-- outside the table, whose head is clipped on a narrow screen -->
    <label v-if="chosen" class="register__all">
      <input
        type="checkbox"
        data-test="choose-all"
        :checked="picked === entries.length"
        :indeterminate="picked > 0 && picked < entries.length"
        @change="emit('choose', entries, pickedBy($event))"
      />
      {{ t("batches.start.pickAll") }}
    </label>
    <!-- Named, and focusable while the table scrolls sideways: a keyboard can only scroll what it can reach -->
    <div
      ref="scroller"
      class="register__scroll"
      :tabindex="overflowing ? 0 : undefined"
      role="region"
      :aria-label="t('sources.register.scrollLabel')"
    >
      <!-- roles said outright: stacked on a narrow screen, display: block drops them in some engines -->
      <table role="table" class="register__table">
        <caption class="visually-hidden">{{ t("sources.register.heading") }}</caption>
        <thead role="rowgroup" class="visually-hidden-narrow">
          <tr role="row">
            <th v-if="chosen" role="columnheader" scope="col"><span class="visually-hidden">{{ t("batches.start.column") }}</span></th>
            <th role="columnheader" scope="col">{{ t("sources.register.columns.title") }}</th>
            <th role="columnheader" scope="col">{{ t("sources.register.columns.provenance") }}</th>
            <th role="columnheader" scope="col">{{ t("sources.register.columns.status") }}</th>
            <th role="columnheader" scope="col">{{ t("sources.register.columns.rights") }}</th>
            <th role="columnheader" scope="col">{{ t("sources.register.columns.added") }}</th>
          </tr>
        </thead>
        <tbody role="rowgroup" ref="body">
          <!-- tabindex -1: a target for the focus after "Weitere laden", outside the tab order -->
          <tr role="row" v-for="entry in entries" :key="entry.id" tabindex="-1">
            <td v-if="chosen" role="cell">
              <input
                type="checkbox"
                :aria-label="t('batches.start.pick', { title: entryName(entry) })"
                :checked="chosen.has(entry.id)"
                @change="emit('choose', [entry], pickedBy($event))"
              />
            </td>
            <td role="cell">
              <!-- an import is titled by its file's name, once the fetch has the file -->
              <RouterLink class="register__title" :to="{ name: 'source', params: { id: entry.id } }">
                <bdi>{{ entryName(entry) }}</bdi>
              </RouterLink>
              <span class="register__aside">
                <bdi v-if="entry.file">{{ entry.file.name }}</bdi>
                <template v-else>{{ t("sources.register.noFile") }}</template>
              </span>
              <!-- the seed's candidates share their titles: until a file names one, its address tells
                   it from the others - as text, the row has its one link already -->
              <span v-if="!entry.file && entry.title && entry.url" class="register__aside" data-test="address">
                <bdi>{{ readableAddress(entry.url) }}</bdi>
              </span>
            </td>
            <td role="cell" :data-label="t('sources.register.columns.provenance')">
              {{ word(messages.sources.provenance, entry.provenance) }}
              <span v-if="entry.mine" class="register__aside">{{ t("sources.register.mine") }}</span>
            </td>
            <td role="cell" :data-label="t('sources.register.columns.status')">
              <span class="status-badge" :class="TONE[entry.register_status]">
                {{ word(messages.sources.status, entry.register_status) }}
              </span>
            </td>
            <td role="cell" :data-label="t('sources.register.columns.rights')">{{ word(messages.sources.rights, entry.rights_status) }}</td>
            <td role="cell" :data-label="t('sources.register.columns.added')">
              <time :datetime="entry.created_at">{{ dateFormat.format(new Date(entry.created_at)) }}</time>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="register__foot">
      <!-- a status: "Weitere laden" is heard to have worked -->
      <p class="register__count" role="status">{{ t("sources.register.shown", { shown: entries.length, total }) }}</p>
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
.register__scroll {
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface);
}

.register__scroll:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: 2px;
}

.register__table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--step--1);
}

.register__table th,
.register__table td {
  padding: var(--space-1) var(--space-2);
  text-align: start;
  vertical-align: top;
  border-bottom: 1px solid var(--border);
}

.register__table th {
  font-weight: 600;
  white-space: nowrap;
  background: var(--surface-subtle);
}

.register__table tbody tr:last-child td {
  border-bottom: 0;
}

/* A row takes focus only after "Weitere laden" (SourcesView); it shows where reading goes on. */
.register__table tbody tr:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: -3px;
}

.register__all {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  margin-block-end: var(--space-1);
}

/* WCAG 2.5.8: 24px at least; the rule for every input would stretch it (style.css, .checkbox-field) */
.register input[type="checkbox"] {
  flex: none;
  inline-size: 1.5rem;
  block-size: 1.5rem;
  min-height: 0;
  margin: 0;
  padding: 0;
}

/* The title gets the room; a long one breaks rather than widening every other column. */
/* A target of 24 px of its own (WCAG 2.5.8), not by the rows' spacing alone. */
.register__title {
  display: block;
  padding-block: calc(var(--space-0) / 2);
  min-inline-size: 12rem;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.register__aside {
  display: block;
  color: var(--text-muted);
  font-size: var(--step--2);
  overflow-wrap: anywhere;
}

/* Narrow, an entry is read as a block - its title, then each fact named by its column, whose head no longer
   stands above it - not scrolled sideways. */
@media (max-width: 40rem) {
  .register__table tr {
    display: block;
    padding-block: var(--space-1);
    border-block-end: 1px solid var(--border);
  }

  .register__table td {
    display: block;
    padding-block: 0;
    border-bottom: 0;
  }

  .register__table td[data-label]::before {
    content: attr(data-label) ": ";
    font-weight: 600;
  }

  .register__title {
    min-inline-size: 0;
  }
}

.register__foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
  margin-block-start: var(--space-1);
}

.register__count {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--step--1);
}
</style>
