<script setup lang="ts">
/**
 * Chosen rows of the same work may be one document read twice, and the second could never be frozen (plan M4 A2): asked
 * about before anything goes. For each such work one row is told, or, unless issuer and edition are the same, that
 * they are several editions of it; `answer`: the rows left out.
 */
import { computed, ref, useId } from "vue";

import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { t } from "@/i18n/de";
import type { SameWork } from "@/settlingQuestions";
import { spokenTitle } from "@/settlingWords";

const props = defineProps<{ groups: SameWork[] }>();
const emit = defineEmits<{ answer: [left: string[]]; cancel: [] }>();

const ALL = "all";
const id = useId();
/** By the work's key: the one row that goes on, or all. */
const told = ref<Record<string, string>>({});
const open = computed(() => props.groups.some(({ key }) => !told.value[key]));

function answer(): void {
  const left = props.groups.flatMap(({ key, rows }) => (told.value[key] === ALL ? [] : rows.map(({ row }) => row.id).filter((one) => one !== told.value[key])));
  emit("answer", left);
}
</script>

<template>
  <ConfirmDialog
    :title="t('settling.twice.title')"
    :message="t('settling.twice.message')"
    :confirm-label="t('settling.twice.go')"
    :danger="false"
    :confirm-disabled="open"
    focus-first
    @confirm="answer"
    @cancel="emit('cancel')"
  >
    <fieldset v-for="(group, at) in groups" :key="group.key" class="twice">
      <legend><bdi>{{ group.title }}</bdi></legend>
      <label v-for="{ row, facts } in group.rows" :key="row.id">
        <input v-model="told[group.key]" type="radio" :name="`${id}-${group.key}`" :value="row.id" />
        <span>{{ t("settling.twice.only", { title: spokenTitle(row) }) }} <span class="field__hint">{{ facts }}</span></span>
      </label>
      <p v-if="group.oneOnly" class="field__hint">
        {{ t("settling.twice.same") }}
        <template v-if="group.others">{{ t("settling.twice.others", { titles: group.others }) }}</template>
      </p>
      <template v-else>
        <label>
          <input v-model="told[group.key]" type="radio" :name="`${id}-${group.key}`" :value="ALL" :aria-describedby="`${id}-current-${at}`" />
          <span>{{ t("settling.twice.both") }}</span>
        </label>
        <p :id="`${id}-current-${at}`" class="field__hint">{{ t("settling.twice.current") }}</p>
      </template>
    </fieldset>
  </ConfirmDialog>
</template>

<style scoped>
.twice {
  display: grid;
  gap: var(--space-1);
  margin: 0 0 var(--space-3);
  padding: 0;
  border: 0;
  min-inline-size: 0;
  overflow-wrap: anywhere;
}

.twice legend {
  padding: 0;
  font-weight: 600;
}

.twice label .field__hint {
  display: block;
}

.twice label {
  display: flex;
  align-items: start;
  gap: var(--space-1);
  min-height: 24px;
}

/* The radio beside its words, as .work-form__choice has it (WorkForm.vue). WCAG 2.5.8: 24px at least. */
.twice input[type="radio"] {
  flex: none;
  inline-size: 1.5rem;
  block-size: 1.5rem;
  min-height: 0;
  margin: 0;
  padding: 0;
}
</style>
