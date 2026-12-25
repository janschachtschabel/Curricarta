<script setup lang="ts">
/**
 * The sources of a batch, a page at a time, all or those in one state: where each stands, why it failed or waits, what
 * it is reckoned to cost, and the way to its curriculum. The page is read again while the batch works; only a page or
 * a state the reader asked for is said aloud.
 */
import { computed, nextTick, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import type { BatchDetail, BatchItem, BatchItemState } from "@/api";
import type { SeenSources } from "@/batchPage";
import { itemText, rangeText } from "@/batchWords";
import { messages, t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { useOverflowing } from "@/overflowing";

const props = defineProps<{ batch: BatchDetail; seen: SeenSources; turning: boolean }>();
const emit = defineEmits<{ see: [wanted: SeenSources] }>();

const TONE: Record<BatchItemState, string> = {
  waiting: "neutral",
  fetching: "info",
  converting: "info",
  reckoning: "info",
  prepared: "neutral",
  extracting: "info",
  done: "success",
  failed: "error",
  skipped: "warning",
};
const STATES = Object.keys(messages.batches.itemStates) as BatchItemState[];
const ENDED: ReadonlySet<BatchItemState> = new Set(["done", "failed", "skipped"]);

/** The states a source of the batch is in, and the one chosen though none is left in it. */
const offered = computed(() => STATES.filter((state) => props.batch.counts[state] > 0 || state === props.seen.state));
const count = computed(() => {
  const { items, offset, total } = props.batch;
  return items.length ? t("batches.page.shown", { from: offset + 1, to: offset + items.length, total }) : t("batches.page.noneShown");
});
const first = computed(() => props.batch.offset === 0);
const last = computed(() => props.batch.offset + props.batch.items.length >= props.batch.total);

const scroller = ref<HTMLElement | null>(null);
const overflowing = useOverflowing(scroller, () => props.batch.items);

const status = ref("");
watch(
  () => props.turning,
  async (turning) => {
    if (turning) return;
    await nextTick();
    status.value = sayAnew(status.value, count.value);
  },
);

function choose(event: Event): void {
  const value = (event.target as HTMLSelectElement).value;
  emit("see", { state: value ? (value as BatchItemState) : undefined, offset: 0 });
}

function turn(by: 1 | -1): void {
  if (props.turning || (by === 1 ? last.value : first.value)) return;
  emit("see", { state: props.seen.state, offset: Math.max(0, props.batch.offset + by * props.batch.limit) });
}

/** What reading it costs, as far as it is reckoned; of one begun the whole, where the sum above has its rest. */
function cost({ state, document_id: begun, expected_tokens: from, unfavourable_tokens: to }: BatchItem): string {
  if (ENDED.has(state)) return t("batches.page.noCost");
  if (from === null || to === null) return t("batches.page.noCostYet");
  return begun ? t("batches.page.wholeCost", { tokens: rangeText(from, to) }) : rangeText(from, to);
}
</script>

<template>
  <section class="batch-sources" aria-labelledby="batch-sources">
    <h2 id="batch-sources">{{ t("batches.page.sources") }}</h2>
    <div class="field batch-sources__filter">
      <label for="batch-item-state">{{ t("batches.page.filter") }}</label>
      <select id="batch-item-state" :value="seen.state ?? ''" @change="choose">
        <option value="">{{ t("batches.page.all") }}</option>
        <option v-for="state in offered" :key="state" :value="state">
          {{ t("batches.page.stateCount", { state: messages.batches.itemStates[state], count: batch.counts[state] }) }}
        </option>
      </select>
    </div>
    <div
      ref="scroller"
      class="batch-sources__scroll"
      :tabindex="overflowing ? 0 : undefined"
      role="region"
      :aria-label="t('batches.page.scrollLabel')"
      :aria-busy="turning || undefined"
    >
      <!-- roles said outright: stacked on a narrow screen, display: block drops them in some engines -->
      <table role="table" class="batch-sources__table">
        <caption class="visually-hidden">{{ t("batches.page.sources") }}</caption>
        <thead role="rowgroup" class="visually-hidden-narrow">
          <tr role="row">
            <th role="columnheader" scope="col">{{ t("batches.page.columns.source") }}</th>
            <th role="columnheader" scope="col">{{ t("batches.page.columns.state") }}</th>
            <th role="columnheader" scope="col">{{ t("batches.page.columns.cost") }}</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          <tr v-for="item in batch.items" :key="item.position" role="row">
            <td role="cell">
              <RouterLink v-if="item.source_id" class="batch-sources__title" :to="{ name: 'source', params: { id: item.source_id } }">
                <bdi>{{ item.source_title || t("sources.untitled") }}</bdi>
              </RouterLink>
              <template v-else>{{ t("batches.page.sourceGone") }}</template>
            </td>
            <td role="cell" :data-label="t('batches.page.columns.state')">
              <span class="status-badge" :class="TONE[item.state]">{{ messages.batches.itemStates[item.state] }}</span>
              <span v-if="itemText(item)" class="batch-sources__why">{{ itemText(item) }}</span>
              <span v-if="item.note" class="batch-sources__why">{{ t(`batches.notes.${item.note}`) }}</span>
              <RouterLink
                v-if="item.document_id"
                class="batch-sources__way"
                data-test="item-document"
                :to="{ name: 'document', params: { id: item.document_id } }"
              >
                {{ t("batches.page.toDocument") }}<span class="visually-hidden">: <bdi>{{ item.source_title }}</bdi></span>
              </RouterLink>
              <RouterLink
                v-if="item.begun_document_id"
                class="batch-sources__way"
                data-test="item-begun"
                :to="{ name: 'document', params: { id: item.begun_document_id } }"
              >
                {{ t("batches.page.toBegun") }}<span class="visually-hidden">: <bdi>{{ item.source_title }}</bdi></span>
              </RouterLink>
            </td>
            <td role="cell" :data-label="t('batches.page.columns.cost')">{{ cost(item) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="batch-sources__foot">
      <p class="batch-sources__count" data-test="sources-count">{{ count }}</p>
      <!-- both stay in the page, so the one pressed keeps the keyboard -->
      <template v-if="!first || !last">
        <button type="button" class="btn secondary btn-sm" data-test="previous" :aria-disabled="first || turning || undefined" @click="turn(-1)">
          {{ t("batches.page.previous") }}
        </button>
        <button type="button" class="btn secondary btn-sm" data-test="next" :aria-disabled="last || turning || undefined" @click="turn(1)">
          {{ t("batches.page.next") }}
        </button>
      </template>
    </div>
    <p class="visually-hidden" role="status">{{ status }}</p>
  </section>
</template>

<style scoped>
.batch-sources__filter {
  inline-size: min(24rem, 100%);
}

.batch-sources__scroll {
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface);
}

.batch-sources__scroll:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: 2px;
}

.batch-sources__table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--step--1);
}

.batch-sources__table th,
.batch-sources__table td {
  padding: var(--space-1) var(--space-2);
  text-align: start;
  vertical-align: top;
  border-bottom: 1px solid var(--border);
}

.batch-sources__table th {
  font-weight: 600;
  background: var(--surface-subtle);
}

.batch-sources__table tbody tr:last-child td {
  border-bottom: 0;
}

/* Targets of 24 px of their own (WCAG 2.5.8), not by the rows' spacing alone. */
.batch-sources__title,
.batch-sources__way {
  display: block;
  padding-block: calc(var(--space-0) / 2);
  overflow-wrap: anywhere;
}

.batch-sources__title {
  hyphens: auto;
  min-inline-size: 12rem;
  font-weight: 500;
}

.batch-sources__why {
  display: block;
  max-width: var(--reading-width);
  overflow-wrap: break-word;
}

/* Narrow, a source is read as a block: its title, then each fact named by its column. */
@media (max-width: 40rem) {
  .batch-sources__table tr {
    display: block;
    padding-block: var(--space-1);
    border-block-end: 1px solid var(--border);
  }

  .batch-sources__table td {
    display: block;
    padding-block: 0;
    border-bottom: 0;
  }

  .batch-sources__table td[data-label]::before {
    content: attr(data-label) ": ";
    font-weight: 600;
  }

  .batch-sources__title {
    min-inline-size: 0;
  }
}

.batch-sources__foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
  margin-block-start: var(--space-1);
}

.batch-sources__count {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--step--1);
}
</style>
