<script setup lang="ts">
/** Which curricula the editors' list shows (plan M4 A2; SettlingView.vue): those of one Land and one sector. */
import { SECTORS } from "@/curriculumFilters";
import { messages, t } from "@/i18n/de";
import { COUNTRIES } from "@/registerFilters";
import type { SettlingFilters } from "@/settlingList";

const model = defineModel<SettlingFilters>({ required: true });
/** While a pass runs the list stays as it is. */
defineProps<{ locked: boolean }>();

const chosen = (event: Event): string => (event.target as HTMLSelectElement).value;
</script>

<template>
  <div class="field-grid settling-filter">
    <div class="field">
      <label for="settling-region">{{ t("sources.filter.country") }}</label>
      <select id="settling-region" class="form-select" data-test="filter-region" aria-describedby="settling-region-hint" :disabled="locked" :value="model.region" @change="model = { ...model, region: chosen($event) }">
        <option value="">{{ t("sources.filter.anyCountry") }}</option>
        <option v-for="code in COUNTRIES" :key="code" :value="code">{{ messages.sources.countries[code] }}</option>
      </select>
      <p id="settling-region-hint" class="field__hint">{{ t("settling.regionHint") }}</p>
    </div>
    <div class="field">
      <label for="settling-sector">{{ t("documents.page.facts.sector") }}</label>
      <select id="settling-sector" class="form-select" :disabled="locked" :value="model.sector" @change="model = { ...model, sector: chosen($event) }">
        <option value="">{{ t("curricula.filter.anySector") }}</option>
        <option v-for="one in SECTORS" :key="one" :value="one">{{ messages.documents.sectors[one] }}</option>
      </select>
    </div>
  </div>
</template>

<style scoped>
.settling-filter {
  margin-block-end: var(--space-2);
}
</style>
