<script setup lang="ts">
/** Which curricula are searched (plan M4 A5): of a country, a sector, and of school a subject and a stage, told as in the holdings. */
import { SECTORS } from "@/curriculumFilters";
import { SCHOOL_STAGES, SUBJECT_LINES } from "@/holdingsFilters";
import { messages, t } from "@/i18n/de";
import { COUNTRIES } from "@/registerFilters";
import { ofSchool, type SearchAsked } from "@/searchPlace";

const model = defineModel<SearchAsked>({ required: true });

const subjects = messages.facets.subjects as Record<string, string>;
const chosen = (event: Event) => (event.target as HTMLSelectElement).value;

/** What another sector does not offer stays not chosen. */
function setSector(event: Event): void {
  const sector = SECTORS.find((one) => one === chosen(event)) ?? "";
  model.value = { ...model.value, sector, ...(!ofSchool(sector) && { subject: "", stage: "" }) };
}
</script>

<template>
  <div class="field-grid">
    <div class="field">
      <label for="search-region">{{ t("sources.filter.country") }}</label>
      <select id="search-region" class="form-select" aria-describedby="search-region-hint" :value="model.region" @change="model = { ...model, region: chosen($event) }">
        <option value="">{{ t("sources.filter.anyCountry") }}</option>
        <option v-for="code in COUNTRIES" :key="code" :value="code">{{ messages.sources.countries[code] }}</option>
      </select>
      <p id="search-region-hint" class="field__hint">{{ t("curricula.filter.regionHint", { all: messages.sources.countries.DE }) }}</p>
    </div>
    <div class="field">
      <label for="search-sector">{{ t("documents.page.facts.sector") }}</label>
      <select id="search-sector" class="form-select" :value="model.sector" @change="setSector">
        <option value="">{{ t("curricula.filter.anySector") }}</option>
        <option v-for="one in SECTORS" :key="one" :value="one">{{ messages.documents.sectors[one] }}</option>
      </select>
    </div>
    <template v-if="ofSchool(model.sector)">
      <div class="field">
        <label for="search-subject">{{ t("facets.facts.subject") }}</label>
        <select id="search-subject" class="form-select" aria-describedby="search-school-hint" :value="model.subject" @change="model = { ...model, subject: chosen($event) }">
          <option value="">{{ t("wordingSearch.anySubject") }}</option>
          <option v-for="one in SUBJECT_LINES" :key="one" :value="one">{{ subjects[one] }}</option>
        </select>
      </div>
      <div class="field">
        <label for="search-stage">{{ t("holdings.filter.stage") }}</label>
        <select id="search-stage" class="form-select" aria-describedby="search-school-hint" :value="model.stage" @change="model = { ...model, stage: chosen($event) }">
          <option value="">{{ t("holdings.filter.anyStage") }}</option>
          <option v-for="one in SCHOOL_STAGES" :key="one" :value="one">{{ messages.facets.stages[one] }}</option>
        </select>
      </div>
    </template>
  </div>
  <p v-if="ofSchool(model.sector)" id="search-school-hint" class="field__hint">{{ t("wordingSearch.schoolHint") }}</p>
  <div class="field checkbox-field">
    <input id="search-mine" type="checkbox" :checked="model.mine" @change="model = { ...model, mine: ($event.target as HTMLInputElement).checked }" />
    <label for="search-mine">{{ t("wordingSearch.mine") }}</label>
  </div>
</template>
