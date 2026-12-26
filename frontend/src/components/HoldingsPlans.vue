<script setup lang="ts">
/**
 * The curricula behind a cell (plan M4 A4): the server counts the cell by the very condition this list is read by.
 * An edition another took the place of is shown when asked for (`older`, kept in the address by the page).
 */
import { onMounted, ref, watch } from "vue";

import { pageDocuments, type CellFilters } from "@/api";
import CurriculumTable from "@/components/CurriculumTable.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import { t } from "@/i18n/de";
import { useRegisterPage } from "@/useRegisterPage";

const props = defineProps<{ asked: CellFilters; /** How many older editions there are; null until it is known. */ olderCount: number | null }>();
const older = defineModel<boolean>("older", { required: true });

const heading = ref<HTMLElement | null>(null);
const table = ref<InstanceType<typeof CurriculumTable> | null>(null);
const { page, loading, loadingMore, failure, partial, filterNotice, load, more } = useRegisterPage(
  {
    list: pageDocuments,
    asked: () => ({ mapped: true, ...props.asked, ...(older.value && { superseded: true }) }),
    words: {
      shown: (shown, total) => t("curricula.shown", { shown, total }),
      none: t("holdings.cell.nothingHere"),
      loadFailed: t("curricula.loadFailed"),
      reloadFailed: t("curricula.reloadFailed"),
      moreFailed: t("curricula.moreFailed"),
    },
  },
  { heading: () => heading.value, row: (index) => table.value?.row(index) },
);
onMounted(() => void load());
watch([() => props.asked, older], () => void load());
</script>

<template>
  <section aria-labelledby="holdings-plans">
    <h3 id="holdings-plans" ref="heading" tabindex="-1">{{ t("holdings.plansHeading") }}</h3>
    <!-- aria-pressed: the button stays where it was pressed, and says which list this is -->
    <p v-if="olderCount || older">
      <button type="button" class="btn secondary btn-sm" data-test="older" :aria-pressed="older" @click="older = !older">
        {{ olderCount ? t("holdings.showOlder", { count: olderCount }) : t("holdings.showOlderAny") }}
      </button>
    </p>
    <p class="visually-hidden" role="status">{{ filterNotice }}</p>
    <LoadingState v-if="loading && !page" />
    <div v-else :aria-busy="loading || undefined">
      <ErrorState v-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="load({ focus: () => heading })" />
      <p v-else-if="page && !page.entries.length">{{ t("holdings.cell.nothingHere") }}</p>
      <CurriculumTable v-else-if="page" ref="table" :entries="page.entries" :total="page.total" :loading-more="loadingMore || loading" @more="more" />
    </div>
    <PartialState :notice="partial?.notice ?? null" :retry="partial !== null" @retry="partial?.retry()" />
  </section>
</template>
