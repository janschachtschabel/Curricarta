<script setup lang="ts">
/**
 * The batches of sources of the account, an admin's all, newest first (plan M4v B5): how each stands and how far it
 * is, a page at a time as the register is read (useRegisterPage.ts). A batch is made of sources picked in the
 * register, which the page leads to.
 */
import { onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { listBatches } from "@/api";
import { BATCH_TONE, farOf } from "@/batchWords";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import { LOCALE, messages, t } from "@/i18n/de";
import { useRegisterPage } from "@/useRegisterPage";

const dateFormat = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium" });
const heading = ref<HTMLElement | null>(null);
const list = ref<HTMLUListElement | null>(null);

const { page, loading, loadingMore, failure, partial, load, more } = useRegisterPage(
  {
    list: async (_asked: object, part) => {
      const { batches, ...rest } = await listBatches(part);
      return { ...rest, entries: batches };
    },
    asked: () => ({}),
    words: {
      shown: (shown, total) => t("batches.shown", { shown, total }),
      none: "",
      loadFailed: t("batches.loadFailed"),
      reloadFailed: t("batches.loadFailed"),
      moreFailed: t("batches.moreFailed"),
    },
  },
  { heading: () => heading.value, row: (index) => list.value?.children[index] as HTMLElement | undefined },
);

onMounted(() => load());
</script>

<template>
  <div class="page batches">
    <h1>{{ t("batches.heading") }}</h1>
    <p class="batches__lead">{{ t("batches.intro") }}</p>
    <p><RouterLink :to="{ name: 'sources' }" data-test="to-register">{{ t("batches.toRegister") }}</RouterLink></p>
    <section aria-labelledby="batches-list">
      <!-- tabindex -1: where the focus goes when a notice's retry button goes with the notice -->
      <h2 id="batches-list" ref="heading" tabindex="-1">{{ t("batches.listHeading") }}</h2>
      <LoadingState v-if="loading && !page" />
      <ErrorState
        v-else-if="failure"
        :message="failure.text"
        :reason="failure.reason"
        :explanation="failure.explanation"
        @retry="load({ focus: () => heading })"
      />
      <EmptyState v-else-if="page && !page.entries.length" :level="3" :title="t('batches.emptyTitle')" :body="t('batches.emptyBody')" />
      <template v-else-if="page">
        <!-- role: list-style none takes it from a list in Safari -->
        <ul ref="list" class="batches__list" role="list" data-test="batches">
          <!-- tabindex -1: a target for the focus after "Weitere laden", outside the tab order -->
          <li v-for="batch in page.entries" :key="batch.id" class="card batches__one" tabindex="-1">
            <RouterLink class="batches__title" :to="{ name: 'batch', params: { id: batch.id } }"><bdi>{{ batch.title }}</bdi></RouterLink>
            <span class="status-badge" :class="BATCH_TONE[batch.state]">{{ messages.batches.states[batch.state] }}</span>
            <p>{{ farOf(batch).words }}</p>
            <p class="batches__aside">
              {{ t("batches.made", { date: dateFormat.format(new Date(batch.created_at)) }) }}
              <template v-if="!batch.mine">, {{ t("batches.anothers") }}</template>
            </p>
          </li>
        </ul>
        <div class="batches__foot">
          <p class="batches__count" role="status" data-test="batches-count">
            {{ t("batches.shown", { shown: page.entries.length, total: page.total }) }}
          </p>
          <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
          <button
            v-if="page.entries.length < page.total"
            type="button"
            class="btn secondary btn-sm"
            data-test="more"
            :aria-disabled="loadingMore || undefined"
            @click="more"
          >
            {{ t("sources.register.more") }}
          </button>
        </div>
      </template>
      <!-- always in the page, so its first notice is read out -->
      <PartialState :notice="partial?.notice ?? null" :retry="partial !== null" @retry="partial?.retry()" />
    </section>
  </div>
</template>

<style scoped>
.batches__lead {
  max-width: var(--reading-width);
  margin: 0 0 var(--space-2);
  font-size: var(--step-1);
  color: var(--text-muted);
}

.batches__list {
  display: grid;
  gap: var(--space-1);
  margin: 0;
  padding: 0;
  list-style: none;
}

.batches__one {
  display: grid;
  gap: var(--space-0);
  justify-items: start;
  margin: 0;
}

.batches__one:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: 2px;
}

.batches__one p {
  margin: 0;
}

/* A target of 24 px of its own (WCAG 2.5.8). */
.batches__title {
  display: block;
  padding-block: calc(var(--space-0) / 2);
  font-weight: 600;
  overflow-wrap: anywhere;
}

.batches__aside,
.batches__count {
  color: var(--text-muted);
  font-size: var(--step--1);
}

.batches__foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
  margin-block: var(--space-1);
}

.batches__count {
  margin: 0;
}
</style>
