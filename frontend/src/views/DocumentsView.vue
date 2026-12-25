<script setup lang="ts">
/**
 * The curricula an account may read (plan M4v A5): the published ones, its own, and to the editors all - a page at a
 * time, as far as the filter lets them through, the filter in the address. Read and told as the register is
 * (SourcesView.vue, useRegisterPage.ts). Come back to by the browser, it shows as many as when it was left, as far as
 * one reading goes, the keyboard at the one gone to; the way back of the curricula's own pages keeps the filter
 * (curriculaPlace.ts).
 */
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { pageDocuments } from "@/api";
import CurriculumFilter from "@/components/CurriculumFilter.vue";
import CurriculumTable from "@/components/CurriculumTable.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import { keepCurricula, leaveBy, takeLeft } from "@/curriculaPlace";
import { askedOf, filtersFromQuery, queryOf, type CurriculumFilters } from "@/curriculumFilters";
import { t } from "@/i18n/de";
import { sameAsked } from "@/registerFilters";
import { isEditor } from "@/session";
import { useRegisterPage } from "@/useRegisterPage";

// the editors see every account's
const intro = computed(() => t(isEditor() ? "curricula.introOfEditors" : "curricula.intro"));
const table = ref<InstanceType<typeof CurriculumTable> | null>(null);
const heading = ref<HTMLElement | null>(null);
const route = useRoute();
const router = useRouter();
const filters = ref<CurriculumFilters>(filtersFromQuery(route.query));

const { page, loading, loadingMore, failure, partial, pageFiltered, filterNotice, load, more } = useRegisterPage(
  {
    list: pageDocuments,
    asked: () => askedOf(filters.value),
    words: {
      shown: (shown, total) => t("curricula.shown", { shown, total }),
      none: t("curricula.filter.none"),
      loadFailed: t("curricula.loadFailed"),
      reloadFailed: t("curricula.reloadFailed"),
      moreFailed: t("curricula.moreFailed"),
    },
  },
  { heading: () => heading.value, row: (index) => table.value?.row(index) },
);

// replace, not push: a filter's change is no step the way back has to walk
watch(filters, (value) => {
  void router.replace({ query: queryOf(value) });
  void load();
});

// The address changed from elsewhere - the navigation's link, without the filter: the filter follows it. Only under
// the route the page was mounted at, as a leaving transition keeps it under the next page's address (SourcesView.vue)
const ownRoute = route.name;
watch(
  () => route.query,
  (query) => {
    if (route.name !== ownRoute) return;
    const held = filtersFromQuery(query);
    if (!sameAsked(held, filters.value)) filters.value = held;
  },
);

watch(
  () => route.fullPath,
  (path) => {
    if (route.name === ownRoute) keepCurricula(path);
  },
  { immediate: true },
);

function leave(id: string): void {
  leaveBy({ id, shown: page.value?.entries.length ?? 0 });
}

onMounted(() => {
  const left = takeLeft();
  if (!left) return void load();
  const row = () => table.value?.row(page.value?.entries.findIndex((one) => one.id === left.id) ?? -1);
  void load({ shown: left.shown, focus: row });
});
</script>

<template>
  <div class="page curricula-page">
    <h1>{{ t("curricula.heading") }}</h1>
    <p class="curricula-page__lead">{{ intro }}</p>
    <section aria-labelledby="curricula-list">
      <div class="curricula-page__head">
        <!-- tabindex -1: where the focus goes when a notice's retry button goes with the notice -->
        <h2 id="curricula-list" ref="heading" tabindex="-1">{{ t("curricula.listHeading") }}</h2>
        <!-- quiet: the filter's status says what the reading brings -->
        <LoadingState
          class="curricula-page__reading"
          :class="{ 'curricula-page__reading--idle': !(loading && page) }"
          quiet
          :label="t('sources.register.reading')"
        />
      </div>
      <CurriculumFilter v-model="filters" />
      <!-- always in the page, so the first "nothing matches" is read out -->
      <p class="visually-hidden" role="status">{{ filterNotice }}</p>
      <LoadingState v-if="loading && !page" />
      <!-- busy while what it shows is read again; the regions that speak stay outside -->
      <div v-else class="curricula-page__results" :aria-busy="loading || undefined">
        <ErrorState
          v-if="failure"
          :message="failure.text"
          :reason="failure.reason"
          :explanation="failure.explanation"
          @retry="load({ focus: () => heading })"
        />
        <EmptyState
          v-else-if="page && !page.entries.length && pageFiltered"
          :level="3"
          :title="t('curricula.noMatchTitle')"
          :body="t('curricula.noMatchBody')"
        />
        <EmptyState v-else-if="page && !page.entries.length" :level="3" :title="t('curricula.emptyTitle')" :body="t('curricula.emptyBody')" />
        <CurriculumTable v-else-if="page" ref="table" :entries="page.entries" :total="page.total" :loading-more="loadingMore || loading" @more="more" @leave="leave" />
      </div>
      <!-- always in the page, so its first notice is read out -->
      <PartialState :notice="partial?.notice ?? null" :retry="partial !== null" @retry="partial?.retry()" />
    </section>
  </div>
</template>

<style scoped>
.curricula-page__lead {
  max-width: var(--reading-width);
  font-size: var(--step-1);
  color: var(--text-muted);
  margin: 0 0 var(--space-3);
}

.curricula-page__head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 var(--space-2);
  margin: 0 0 var(--space-1);
}

.curricula-page__head h2,
.curricula-page__reading {
  margin: 0;
}

/* As the register's: shown once a reading has lasted a moment; idle, it keeps its room. */
.curricula-page__reading {
  transition: visibility 0s linear 300ms;
}

.curricula-page__reading--idle {
  visibility: hidden;
  transition-delay: 0s;
}

.curricula-page__results {
  transition: opacity var(--dur-2) var(--ease);
}

.curricula-page__results[aria-busy="true"] {
  opacity: var(--busy-opacity);
  cursor: progress;
}
</style>
