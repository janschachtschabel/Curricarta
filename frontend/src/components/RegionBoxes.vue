<script setup lang="ts">
/** The Länder a curriculum holds in, ticked in a list (ExtractionStart.vue, BatchStart.vue); in the list's order. */
import { useId } from "vue";

import { messages, t } from "@/i18n/de";

const chosen = defineModel<string[]>({ required: true });
defineProps<{ hint: string }>();

const REGIONS = Object.keys(messages.sources.countries) as (keyof typeof messages.sources.countries)[];
const id = useId();

function toggle(code: string, event: Event): void {
  const picked = (event.target as HTMLInputElement).checked;
  chosen.value = REGIONS.filter((one) => (one === code ? picked : chosen.value.includes(one)));
}
</script>

<template>
  <fieldset class="regions" :aria-describedby="`${id}-hint`">
    <legend>{{ t("documents.start.regions") }}</legend>
    <p :id="`${id}-hint`" class="field__hint">{{ hint }}</p>
    <div class="regions__boxes">
      <label v-for="code in REGIONS" :key="code" class="regions__box">
        <input type="checkbox" :value="code" :checked="chosen.includes(code)" @change="toggle(code, $event)" />
        {{ messages.sources.countries[code] }}
      </label>
    </div>
  </fieldset>
</template>

<style scoped>
.regions {
  margin: 0 0 var(--space-2);
  padding: 0;
  border: 0;
}

.regions legend {
  padding: 0;
  font-weight: 600;
}

/* as many columns as fit: at 320px one, a long name wraps within its own */
.regions__boxes {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(14rem, 100%), 1fr));
  gap: var(--space-0) var(--space-2);
}

.regions__box {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  min-height: 24px;
}

/* The box beside its name, as .checkbox-field has it (style.css): the rule for every input would
   stretch it across the column and push the name to the far end. WCAG 2.5.8: 24px at least. */
.regions__box input[type="checkbox"] {
  flex: none;
  inline-size: 1.5rem;
  block-size: 1.5rem;
  min-height: 0;
  margin: 0;
  padding: 0;
}
</style>
