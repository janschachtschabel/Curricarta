<script setup lang="ts">
/**
 * The search in the wording of curricula, for every account (plan M4 A5): the sections in which all words stand, by
 * curriculum. It searches as it is sent, and again as a filter changes. How it searches stands under it, and of
 * how many curricula it read the wording, of how many the headings alone, above what it found. What was searched
 * for stands in the history's entry, not in the address (searchPlace.ts).
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from "vue";

import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import HitList from "@/components/HitList.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import SearchHelp from "@/components/SearchHelp.vue";
import { SECTORS } from "@/curriculumFilters";
import { messages, t } from "@/i18n/de";
import { COUNTRIES, MAX_SEARCH_SIGNS } from "@/registerFilters";
import { keepSearch, searchLeft, type SearchAsked } from "@/searchPlace";
import { ensureSession } from "@/session";
import { useWordingSearch } from "@/wordingSearch";

const { page, loading, loadingMore, failure, partial, fault, said, search, more } = useWordingSearch();
const typed = ref("");
/** What was searched for last; blank before the first search. */
const asked = reactive<SearchAsked>({ q: "", region: "", sector: "", mine: false });
/** The words the answer shown is to, while others are typed or searched for. */
const answered = ref("");
/** An answer after it must not write into the next page's history entry. */
let left = false;
const field = ref<HTMLInputElement | null>(null);
const heading = ref<HTMLElement | null>(null);
const hits = ref<InstanceType<typeof HitList> | null>(null);

const searched = computed(() => {
  const told = page.value;
  if (!told) return "";
  const counts = [
    ["searchedWhole", told.searched_whole, true],
    ["searchedTitles", told.searched_titles, false],
    ["notSearchable", told.not_searchable, false],
    ["draftsLeftOut", told.drafts_left_out, false],
  ] as const;
  return counts.filter(([, count, always]) => always || count > 0).map(([key, count]) => t(`wordingSearch.${key}`, { count })).join(" ");
});
const nothingToSearch = computed(() => {
  const told = page.value;
  return told !== null && told.searched_whole + told.searched_titles + told.not_searchable === 0;
});

async function run(shown = 0): Promise<boolean> {
  keepSearch(asked, shown);
  const { q } = asked;
  const came = await search(asked, shown);
  if (came) answered.value = q;
  if (fault.value) field.value?.focus();
  return came;
}

function submit(): void {
  const q = typed.value.trim();
  if (!q) {
    fault.value = t("wordingSearch.missing");
    field.value?.focus();
    return;
  }
  asked.q = q;
  void run();
}

function filter(changes: Partial<SearchAsked>): void {
  Object.assign(asked, changes);
  if (asked.q) void run();
}

/** The alert goes with its button: the keyboard to what came in its place. */
async function again(): Promise<void> {
  if (!(await run())) return;
  await nextTick();
  heading.value?.focus();
}

async function further(): Promise<void> {
  const first = await more();
  if (left) return;
  if (page.value) keepSearch(asked, page.value.documents.length);
  if (first < 0) return;
  await nextTick();
  hits.value?.item(first)?.focus();
}

const chosen = (event: Event) => (event.target as HTMLSelectElement).value;

onMounted(async () => {
  await ensureSession(); // after a reload: whose search it was is asked
  if (left) return;
  const before = searchLeft();
  if (!before || typed.value) return; // or somebody typed meanwhile
  Object.assign(asked, before.asked);
  typed.value = asked.q;
  void run(before.shown);
});
onBeforeUnmount(() => {
  left = true;
});
</script>

<template>
  <div class="page search-page">
    <h1>{{ t("wordingSearch.heading") }}</h1>
    <p class="search-page__lead">{{ t("wordingSearch.intro") }}</p>
    <form class="search-page__form" role="search" novalidate @submit.prevent="submit">
      <div class="search-page__term">
        <div class="field">
          <label for="search-term">{{ t("wordingSearch.term") }}</label>
          <!-- autocomplete off: the browser would keep what was searched for -->
          <input
            id="search-term"
            ref="field"
            v-model="typed"
            type="search"
            autocomplete="off"
            :maxlength="MAX_SEARCH_SIGNS"
            :aria-invalid="fault ? true : undefined"
            :aria-describedby="fault ? 'search-fault search-hint' : 'search-hint'"
          />
        </div>
        <button type="submit" class="btn primary">{{ t("wordingSearch.submit") }}</button>
      </div>
      <p v-if="fault" id="search-fault" class="field__error">{{ fault }}</p>
      <p id="search-hint" class="field__hint search-page__hint">{{ t("wordingSearch.termHint") }}</p>
      <div class="field-grid">
        <div class="field">
          <label for="search-region">{{ t("sources.filter.country") }}</label>
          <select id="search-region" class="form-select" aria-describedby="search-region-hint" :value="asked.region" @change="filter({ region: chosen($event) })">
            <option value="">{{ t("sources.filter.anyCountry") }}</option>
            <option v-for="code in COUNTRIES" :key="code" :value="code">{{ messages.sources.countries[code] }}</option>
          </select>
          <p id="search-region-hint" class="field__hint">{{ t("curricula.filter.regionHint", { all: messages.sources.countries.DE }) }}</p>
        </div>
        <div class="field">
          <label for="search-sector">{{ t("documents.page.facts.sector") }}</label>
          <select id="search-sector" class="form-select" :value="asked.sector" @change="filter({ sector: SECTORS.find((one) => one === chosen($event)) ?? '' })">
            <option value="">{{ t("curricula.filter.anySector") }}</option>
            <option v-for="one in SECTORS" :key="one" :value="one">{{ messages.documents.sectors[one] }}</option>
          </select>
        </div>
      </div>
      <div class="field checkbox-field">
        <input id="search-mine" type="checkbox" :checked="asked.mine" @change="filter({ mine: ($event.target as HTMLInputElement).checked })" />
        <label for="search-mine">{{ t("wordingSearch.mine") }}</label>
      </div>
    </form>
    <!-- always in the page, so the first answer is read out -->
    <p class="visually-hidden" role="status" data-test="said">{{ said }}</p>
    <LoadingState v-if="loading && !page" :label="t('wordingSearch.searching')" />
    <ErrorState v-else-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="again" />
    <section v-else-if="page" class="search-page__results" aria-labelledby="search-results" :aria-busy="loading || undefined">
      <!-- tabindex -1: where the focus goes when the alert's retry button goes with the alert -->
      <h2 id="search-results" ref="heading" tabindex="-1">{{ t("wordingSearch.resultsHeading", { q: answered }) }}</h2>
      <p class="search-page__searched" data-test="searched">{{ searched }}</p>
      <EmptyState v-if="nothingToSearch" :level="3" :title="t('wordingSearch.nothingToSearchTitle')" :body="t('wordingSearch.nothingToSearchBody')" />
      <EmptyState v-else-if="!page.documents.length" :level="3" :title="t('wordingSearch.noneTitle')" :body="t('wordingSearch.noneBody')" />
      <template v-else>
        <HitList ref="hits" :documents="page.documents" />
        <div class="search-page__foot">
          <p role="status">{{ t("wordingSearch.shown", { shown: page.documents.length, total: page.total_documents }) }}</p>
          <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
          <button v-if="page.documents.length < page.total_documents" data-test="more" type="button" class="btn secondary btn-sm" :aria-disabled="loadingMore || loading || undefined" @click="further">
            {{ t("wordingSearch.more") }}
          </button>
        </div>
      </template>
    </section>
    <PartialState :notice="partial" />
    <!-- under what was found, which it would push off the screen -->
    <SearchHelp />
  </div>
</template>

<style scoped>
.search-page__lead {
  max-width: var(--reading-width);
  font-size: var(--step-1);
  color: var(--text-muted);
  margin: 0 0 var(--space-3);
}

.search-page__form {
  max-width: var(--reading-width);
}

/* The field takes the room, its button beside it at the field's foot, under it where there is none. */
.search-page__term {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: var(--space-1) var(--space-2);
  margin-block-end: var(--space-0);
}

.search-page__term .field {
  flex: 1 1 14rem;
  margin: 0;
}

.search-page__hint {
  margin-block-end: var(--space-2);
}

.search-page__results h2 {
  overflow-wrap: anywhere; /* it holds what somebody typed */
}

.search-page__searched {
  max-width: var(--reading-width);
  color: var(--text-muted);
  margin: 0 0 var(--space-3);
}

.search-page__results {
  transition: opacity var(--dur-2) var(--ease);
}

.search-page__results[aria-busy="true"] {
  opacity: var(--busy-opacity);
  cursor: progress;
}

.search-page__foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
  margin-block-start: var(--space-2);
  color: var(--text-muted);
  font-size: var(--step--1);
}

.search-page__foot p {
  margin: 0;
}
</style>
