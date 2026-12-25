<script setup lang="ts">
/**
 * What the page of curricula shows (plan M4v A5): those that hold a search, of one Land and one sector. As in the
 * register (RegisterFilter) the search goes when sent, or when the field's own button empties it, and each change
 * hands on a new value. The editors, who see all, choose among the published and the others. A Land finds what is
 * marked for it alone: where those for all Länder are, its hint says.
 */
import { ref, watch } from "vue";

import { publishedOf, SECTORS, type CurriculumFilters } from "@/curriculumFilters";
import { messages, t } from "@/i18n/de";
import { COUNTRIES, MAX_SEARCH_SIGNS } from "@/registerFilters";
import { isEditor } from "@/session";

const model = defineModel<CurriculumFilters>({ required: true });

function set(changes: Partial<CurriculumFilters>): void {
  model.value = { ...model.value, ...changes };
}

// what is typed, until sent; the address's search when that changes (back, the navigation's link)
const typed = ref(model.value.q);
watch(
  () => model.value.q,
  (now) => (typed.value = now),
);

function search(): void {
  const q = typed.value.trim();
  if (q !== model.value.q) set({ q });
}

const chosen = (event: Event) => (event.target as HTMLSelectElement).value;
</script>

<template>
  <div class="curriculum-filter">
    <form class="curriculum-filter__search" role="search" @submit.prevent="search">
      <div class="field">
        <label for="curricula-search">{{ t("curricula.filter.search") }}</label>
        <!-- `search`: Chromium and Safari say so when the field's own "×" empties it, which searches at once -->
        <input id="curricula-search" v-model="typed" type="search" :maxlength="MAX_SEARCH_SIGNS" @search="search" />
      </div>
      <button type="submit" class="btn secondary">{{ t("sources.filter.searchButton") }}</button>
    </form>
    <div class="field-grid">
      <div class="field">
        <label for="curricula-region">{{ t("sources.filter.country") }}</label>
        <select
          id="curricula-region"
          class="form-select"
          aria-describedby="curricula-region-hint"
          :value="model.region"
          @change="set({ region: chosen($event) })"
        >
          <option value="">{{ t("sources.filter.anyCountry") }}</option>
          <option v-for="code in COUNTRIES" :key="code" :value="code">{{ messages.sources.countries[code] }}</option>
        </select>
        <p id="curricula-region-hint" class="field__hint">
          {{ t("curricula.filter.regionHint", { all: messages.sources.countries.DE }) }}
        </p>
      </div>
      <div class="field">
        <label for="curricula-sector">{{ t("documents.page.facts.sector") }}</label>
        <select
          id="curricula-sector"
          class="form-select"
          :value="model.sector"
          @change="set({ sector: SECTORS.find((one) => one === chosen($event)) ?? '' })"
        >
          <option value="">{{ t("curricula.filter.anySector") }}</option>
          <option v-for="one in SECTORS" :key="one" :value="one">{{ messages.documents.sectors[one] }}</option>
        </select>
      </div>
      <div v-if="isEditor()" class="field">
        <label for="curricula-published">{{ t("documents.page.publication.heading") }}</label>
        <select
          id="curricula-published"
          class="form-select"
          :value="model.published"
          @change="set({ published: publishedOf(chosen($event)) })"
        >
          <option value="">{{ t("curricula.filter.anyPublished") }}</option>
          <option value="ja">{{ t("curricula.published") }}</option>
          <option value="nein">{{ t("curricula.unpublished") }}</option>
        </select>
      </div>
    </div>
  </div>
</template>

<style scoped>
.curriculum-filter {
  display: grid;
  gap: var(--space-2);
  margin: 0 0 var(--space-2);
}

/* The field takes the room, its button beside it at the field's foot, under it where there is none. */
.curriculum-filter__search {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: var(--space-1) var(--space-2);
  max-width: var(--reading-width);
}

.curriculum-filter__search .field {
  flex: 1 1 16rem;
  margin: 0;
}
</style>
