<script setup lang="ts">
/**
 * What curricula are held here (plan M4 A4), for every account the same: of schools a table by subject and country,
 * of the other sectors a list by country. What an empty cell means stands above it, always. A cell leads to its list,
 * on this page too, the filter and the cell in the address (holdingsFilters.ts); the way back finds the cell again.
 * The numbers are the server's, each counted by the condition its list is read by.
 */
import { computed, nextTick, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { getCoverage, type Coverage } from "@/api";
import CoverageCountries from "@/components/CoverageCountries.vue";
import CoverageTable from "@/components/CoverageTable.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import HoldingsFilter from "@/components/HoldingsFilter.vue";
import HoldingsKnown from "@/components/HoldingsKnown.vue";
import HoldingsPlans from "@/components/HoldingsPlans.vue";
import LoadingState from "@/components/LoadingState.vue";
import { askedOf, askedOfCell, filtersFromQuery, placeFromQuery, queryOf, type HoldingsFilters } from "@/holdingsFilters";
import { cellAt, lineAt, placeName } from "@/holdingsWords";
import { LOCALE, messages, t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { pageTitle } from "@/pageTitle";
import { sameAsked } from "@/registerFilters";
import { word } from "@/registerWords";

const route = useRoute();
const router = useRouter();
// a leaving transition keeps the page under the next one's address: that is none of its own
const ownRoute = route.name;
const query = ref(route.query);
watch(
  () => route.query,
  (now) => {
    if (route.name === ownRoute) query.value = now;
  },
);
const place = computed(() => placeFromQuery(query.value));
const older = computed({
  get: () => query.value.aeltere === "1",
  set: (value) => void router.replace({ query: queryOf(filters.value, place.value, value) }),
});
const filters = computed<HoldingsFilters>({
  get: () => filtersFromQuery(query.value),
  // replace, not push: a filter's change is no step the way back has to walk
  set: (value) => void router.replace({ query: queryOf(value) }),
});

const coverage = ref<Coverage | null>(null);
// what the numbers shown were counted by: another choice may wait for its own
const countedBy = ref(filters.value);
const loading = ref(false);
const failure = ref<Notice | null>(null);
const said = ref("");
const heading = ref<HTMLElement | null>(null);
const cellHeading = ref<HTMLElement | null>(null);
const root = ref<HTMLElement | null>(null);
let generation = 0;

async function load(): Promise<void> {
  const mine = ++generation;
  const again = coverage.value !== null;
  const asked = filters.value;
  loading.value = true;
  failure.value = null;
  try {
    const found = await getCoverage(askedOf(asked));
    if (mine !== generation) return;
    coverage.value = found;
    countedBy.value = asked;
    if (again) said.value = sayAnew(said.value, t("holdings.cell.plans", { count: found.total }));
  } catch (error) {
    if (mine !== generation) return;
    // the numbers of another filter are none of this one's
    coverage.value = null;
    failure.value = failureNotice(error, t("holdings.loadFailed"));
  } finally {
    if (mine === generation) loading.value = false;
  }
}

async function retry(): Promise<void> {
  await load();
  await nextTick();
  if (!failure.value) heading.value?.focus();
}

watch(
  filters,
  (now, before) => {
    if (!before || !sameAsked(now, before)) void load();
  },
  { immediate: true },
);

const cell = computed(() => {
  if (!coverage.value || !place.value || !sameAsked(countedBy.value, filters.value)) return null;
  return cellAt(lineAt(coverage.value, place.value.subject), place.value.region);
});
const askedOfIt = computed(() => (place.value ? askedOfCell(filters.value, place.value) : null));
const name = computed(() => (place.value ? placeName(place.value, filters.value) : ""));

// the tab names the cell; the keyboard goes along with the cell opened, and back to it
watch(
  name,
  () => (document.title = pageTitle(name.value ? t("holdings.cellTitle", { place: name.value }) : t("app.titles.holdings"))),
  { immediate: true },
);
watch(place, async (now, before) => {
  if (now?.region === before?.region && now?.subject === before?.subject) return;
  await nextTick();
  if (now) return cellHeading.value?.focus();
  if (!before) return;
  const left = root.value?.querySelector<HTMLElement>(`[data-place="${before.subject ?? ""}/${before.region}"]`);
  (left ?? heading.value)?.focus();
});

const timeFormat = new Intl.DateTimeFormat(LOCALE, { timeStyle: "short" });
const selected = computed(() => Boolean(countedBy.value.stage || countedBy.value.schoolForm));
const lead = computed(() => {
  if (!coverage.value) return "";
  const time = timeFormat.format(new Date(coverage.value.as_of));
  const sector = word(messages.documents.sectors, coverage.value.sector);
  return t(selected.value ? "holdings.leadFiltered" : "holdings.lead", { sector, count: coverage.value.total, time });
});
/** What the numbers do not say by themselves, while there is something of the kind. */
const notes = computed(() => {
  if (!coverage.value) return [];
  const now = coverage.value;
  const told = {
    olderEditions: now.older,
    withoutStage: now.without_stage,
    withoutSchoolForm: now.without_school_form,
    withoutSubject: now.without_subject,
    notCounted: now.not_counted,
    olderRules: now.older_rules,
  };
  // where the parts are more than their sum
  const sumOf = (parts: { here: number }[]) => parts.reduce((sum, { here }) => sum + here, 0);
  const twice = {
    severalCountries: now.lines.some((line) => sumOf(line.cells) > line.here),
    severalSubjects: sumOf(now.lines) > now.total,
  };
  return Object.entries({ ...twice, ...told }).flatMap(([key, value]) => (value ? [t(`holdings.notes.${key}`, { count: Number(value) })] : []));
});
</script>

<template>
  <div ref="root" class="page holdings">
    <p v-if="place" class="holdings__back">
      <RouterLink class="back-link" data-test="back" :aria-current="undefined" :to="{ name: 'holdings', query: queryOf(filters) }">{{ t("holdings.back") }}</RouterLink>
    </p>
    <h1 ref="heading" tabindex="-1">{{ t("holdings.heading") }}</h1>
    <template v-if="place && askedOfIt">
      <h2 ref="cellHeading" tabindex="-1">{{ name }}</h2>
      <!-- whether the register knows more, and how many older editions there are, the table says -->
      <ErrorState v-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="retry" />
      <HoldingsPlans v-model:older="older" class="holdings__section" :asked="askedOfIt" :older-count="cell?.older ?? null" />
      <HoldingsKnown v-if="cell?.register === 'known'" class="holdings__section" :asked="askedOfIt" />
    </template>
    <template v-else>
      <div v-if="coverage" class="holdings__lead" data-test="holdings-lead">
        <p>{{ lead }} {{ t("holdings.emptyCell") }} {{ t("holdings.elsewhere") }}</p>
      </div>
      <HoldingsFilter v-model="filters" />
      <!-- always in the page, so its first word is read out -->
      <p class="visually-hidden" role="status" data-test="holdings-said">{{ said }}</p>
      <LoadingState v-if="loading && !coverage" :label="t('holdings.loading')" />
      <ErrorState v-else-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="retry" />
      <div v-else-if="coverage" class="holdings__results" :aria-busy="loading || undefined">
        <ul v-if="notes.length" class="holdings__notes">
          <li v-for="note in notes" :key="note">{{ note }}</li>
        </ul>
        <EmptyState v-if="!coverage.lines.length" :level="2" :title="selected ? t('holdings.emptySelection') : t('holdings.emptyTitle')" :body="t('holdings.emptyBody')" />
        <template v-else-if="coverage.sector === 'school'">
          <CoverageTable :coverage="coverage" :filters="countedBy" />
          <p class="holdings__left-out">{{ t("holdings.leftOut") }}</p>
        </template>
        <CoverageCountries v-else :coverage="coverage" :filters="countedBy" />
      </div>
    </template>
  </div>
</template>

<style scoped>
.holdings__lead,
.holdings__left-out {
  max-width: var(--reading-width);
}

.holdings__notes {
  max-width: var(--reading-width);
  margin: 0 0 var(--space-2);
  padding-inline-start: var(--space-3);
  color: var(--text-muted);
}

.holdings__section {
  margin-block-start: var(--space-3);
}

.holdings__back {
  margin: 0 0 var(--space-2);
}

.holdings__results {
  transition: opacity var(--dur-2) var(--ease);
}

.holdings__results[aria-busy="true"] {
  opacity: var(--busy-opacity);
  cursor: progress;
}
</style>
