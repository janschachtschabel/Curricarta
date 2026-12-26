<script setup lang="ts">
/**
 * What the register knows behind a cell (plan M4 A4): addresses, each once, none of them counted - an address is no
 * curriculum held here. Each leads to its entry's page, which says how far it is.
 */
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { listKnownPlans, type CellFilters } from "@/api";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import { UNKNOWN } from "@/holdingsFilters";
import { messages, t } from "@/i18n/de";
import { useRegisterPage } from "@/useRegisterPage";
import { entryName } from "@/registerWords";

const props = defineProps<{ asked: CellFilters }>();

/** The facts the filter leaves an entry out for that does not name them; not those asked for as unknown. */
const lacking = computed(() =>
  [
    [props.asked.stage, t("holdings.filter.stage")],
    [props.asked.school_form, t("holdings.filter.schoolForm")],
  ]
    .filter(([asked]) => asked && asked !== UNKNOWN)
    .map(([, fact]) => fact)
    .join(t("holdings.known.or")),
);

const heading = ref<HTMLElement | null>(null);
const list = ref<HTMLElement | null>(null);
const { page, loading, loadingMore, failure, partial, filterNotice, load, more } = useRegisterPage(
  {
    list: listKnownPlans,
    asked: () => props.asked,
    words: {
      shown: (shown, total) => t("holdings.known.shown", { shown, total }),
      none: t("holdings.known.none"),
      loadFailed: t("holdings.known.loadFailed"),
      reloadFailed: t("holdings.known.loadFailed"),
      moreFailed: t("holdings.known.moreFailed"),
    },
  },
  { heading: () => heading.value, row: (index) => list.value?.children[index] as HTMLElement | undefined },
);
onMounted(() => void load());
watch(
  () => props.asked,
  () => void load(),
);
</script>

<template>
  <section aria-labelledby="holdings-known">
    <h3 id="holdings-known" ref="heading" tabindex="-1">{{ t("holdings.known.heading") }}</h3>
    <p class="known__note">{{ t("holdings.known.note") }}</p>
    <p v-if="lacking" class="known__note">{{ t("holdings.known.filtered", { facts: lacking }) }}</p>
    <p class="visually-hidden" role="status">{{ filterNotice }}</p>
    <LoadingState v-if="loading && !page" />
    <div v-else :aria-busy="loading || undefined">
      <ErrorState v-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="load({ focus: () => heading })" />
      <p v-else-if="page && !page.entries.length">{{ t("holdings.known.none") }}</p>
      <template v-else-if="page">
        <!-- role: list-style none takes it from a list in Safari -->
        <ul ref="list" class="known__list" role="list" data-test="known">
          <li v-for="plan in page.entries" :key="plan.id" tabindex="-1">
            <RouterLink :to="{ name: 'source', params: { id: plan.id } }"><bdi>{{ entryName({ ...plan, file: null }) }}</bdi></RouterLink>
            <span class="known__status">{{ messages.sources.status[plan.register_status] }}</span>
          </li>
        </ul>
        <p class="known__count" role="status">{{ t("holdings.known.shown", { shown: page.entries.length, total: page.total }) }}</p>
        <button v-if="page.entries.length < page.total" type="button" class="btn secondary btn-sm" :aria-disabled="loadingMore || loading || undefined" @click="more">
          {{ t("sources.register.more") }}
        </button>
      </template>
    </div>
    <PartialState :notice="partial?.notice ?? null" :retry="partial !== null" @retry="partial?.retry()" />
  </section>
</template>

<style scoped>
.known__note {
  max-width: var(--reading-width);
}

.known__list {
  max-width: var(--reading-width);
  margin: 0;
  padding: 0;
  list-style: none;
}

.known__list li {
  display: flex;
  flex-wrap: wrap;
  gap: 0 var(--space-2);
  padding-block: var(--space-0);
  border-block-end: 1px solid var(--border);
  overflow-wrap: anywhere;
}

.known__list li:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: 2px;
}

.known__status,
.known__count {
  color: var(--text-muted);
  font-size: var(--step--1);
}
</style>
