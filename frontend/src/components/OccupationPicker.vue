<script setup lang="ts">
/**
 * An occupation to choose by its name (plan M3c F2; SearchPicker), of the names the directory of the KldB has: one code
 * has many, so a hit is told by both. What to do with it is the caller's: while it is sent (`busy`) nothing more is taken.
 */
import { computed, ref } from "vue";

import { findOccupations, type OccupationName } from "@/api";
import SearchPicker from "@/components/SearchPicker.vue";
import { t } from "@/i18n/de";
import { MOST_FOUND, useWordSearch } from "@/wordSearch";

const props = defineProps<{ busy: boolean }>();
const emit = defineEmits<{ choose: [name: OccupationName]; cancel: [] }>();

const words = ref("");
const { hits, searching, failure, ask } = useWordSearch(
  words,
  async (asked) => (await findOccupations(asked)).map(({ code, name }) => ({ id: `${code} ${name}`, code, name })),
  t("alignments.picker.failed"),
);
const status = computed(() => {
  if (props.busy) return t("occupations.picker.saving");
  const count = hits.value?.length;
  if (count === undefined) return "";
  if (!count) return t("occupations.picker.foundNone");
  return t(count < MOST_FOUND ? "occupations.picker.found" : "occupations.picker.foundMost", { count });
});
</script>

<template>
  <SearchPicker
    v-slot="{ hit }"
    v-model="words"
    :label="t('occupations.picker.label')"
    :list-label="t('occupations.picker.list')"
    :hits="hits"
    :status="status"
    :searching="searching"
    :failure="failure"
    :busy="busy"
    @choose="emit('choose', { code: $event.code, name: $event.name })"
    @cancel="emit('cancel')"
    @again="ask()"
  >
    <bdi>{{ hit.name }}</bdi>
    <span class="search-picker__fact">{{ t("occupations.code", { code: hit.code }) }}</span>
  </SearchPicker>
</template>
