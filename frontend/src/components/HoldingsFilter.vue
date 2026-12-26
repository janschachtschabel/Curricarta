<script setup lang="ts">
/** Which curricula the page of holdings counts (plan M4 A4): of one sector, and of school of a stage and a school form. */
import { SECTORS } from "@/curriculumFilters";
import { SCHOOL_STAGES, UNKNOWN, type HoldingsFilters } from "@/holdingsFilters";
import { messages, t } from "@/i18n/de";

const model = defineModel<HoldingsFilters>({ required: true });

const chosen = (event: Event) => (event.target as HTMLSelectElement).value;

/** Another sector has other stages and forms: none of them stays chosen. */
function setSector(event: Event): void {
  model.value = { sector: SECTORS.find((one) => one === chosen(event)) ?? "school", stage: "", schoolForm: "" };
}
</script>

<template>
  <div class="field-grid holdings-filter">
    <div class="field">
      <label for="holdings-sector">{{ t("documents.page.facts.sector") }}</label>
      <select id="holdings-sector" class="form-select" :value="model.sector" @change="setSector">
        <option v-for="one in SECTORS" :key="one" :value="one">{{ messages.documents.sectors[one] }}</option>
      </select>
    </div>
    <template v-if="model.sector === 'school'">
      <div class="field">
        <label for="holdings-stage">{{ t("holdings.filter.stage") }}</label>
        <select id="holdings-stage" class="form-select" :value="model.stage" @change="model = { ...model, stage: chosen($event) }">
          <option value="">{{ t("holdings.filter.anyStage") }}</option>
          <option v-for="one in SCHOOL_STAGES" :key="one" :value="one">{{ messages.holdings.stages[one] }}</option>
          <option :value="UNKNOWN">{{ t("holdings.filter.unknown") }}</option>
        </select>
      </div>
      <div class="field">
        <label for="holdings-form">{{ t("holdings.filter.schoolForm") }}</label>
        <select id="holdings-form" class="form-select" :value="model.schoolForm" @change="model = { ...model, schoolForm: chosen($event) }">
          <option value="">{{ t("holdings.filter.anySchoolForm") }}</option>
          <option v-for="(name, one) in messages.holdings.schoolForms" :key="one" :value="one">{{ name }}</option>
          <option :value="UNKNOWN">{{ t("holdings.filter.unknown") }}</option>
        </select>
      </div>
    </template>
  </div>
</template>

<style scoped>
.holdings-filter {
  margin: 0 0 var(--space-2);
}
</style>
