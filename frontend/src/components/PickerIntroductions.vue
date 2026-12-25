<script setup lang="ts">
/**
 * Where the few words of Wikipedia at the entries found are from (plan M3d B4; AuthorityPicker.vue): an entry of the
 * list can hold no link, so their source stands below it in one line, and folded out each text whole, cited as
 * everywhere (ArticleIntroduction). Other entries come folded: the page is not to jump as somebody types.
 */
import { computed, ref, useId, watch } from "vue";

import type { AuthorityEntry } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import ArticleIntroduction from "@/components/ArticleIntroduction.vue";
import { dayFormat, t } from "@/i18n/de";

const props = defineProps<{ entries: AuthorityEntry[] }>();

const id = useId();
const open = ref(false);
const told = computed(() => props.entries.flatMap(({ id: entry, label, introduction }) => (introduction ? [{ id: entry, label, introduction }] : [])));
/** All are of one dump and under one licence. */
const source = computed(() => told.value[0]?.introduction);
watch(
  () => props.entries,
  () => (open.value = false),
);
</script>

<template>
  <div v-if="source" class="picker-introductions" data-test="picker-introductions">
    <p>
      {{ t("alignments.introduction.list", { day: dayFormat.format(Date.parse(source.released_on)) }) }}
      <a :href="source.license_url" target="_blank" rel="noopener noreferrer"
        >{{ source.license }} <AppIcon name="newTab" /> <span class="visually-hidden">{{ t("alignments.item.newTab") }}</span></a
      >
    </p>
    <button type="button" class="btn btn-sm secondary" :aria-expanded="open" :aria-controls="open ? `${id}-whole` : undefined" @click="open = !open">
      {{ open ? t("alignments.introduction.fold") : t("alignments.introduction.whole", { count: told.length }) }}
    </button>
    <ul v-if="open" :id="`${id}-whole`">
      <li v-for="one in told" :key="one.id">
        <p><bdi class="picker-introductions__name">{{ one.label }}</bdi> <bdi>{{ one.id }}</bdi></p>
        <ArticleIntroduction :introduction="one.introduction" />
      </li>
    </ul>
  </div>
</template>

<style scoped>
.picker-introductions,
.picker-introductions ul,
.picker-introductions li {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-1);
}

.picker-introductions {
  justify-items: start;
  min-inline-size: 0;
  overflow-wrap: anywhere;
}

.picker-introductions ul {
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.picker-introductions p {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--step--1);
}

.picker-introductions .picker-introductions__name {
  color: var(--text);
  font-weight: 600;
}

/* A sentence, not a word: it wraps where the page is narrow. */
.picker-introductions .btn {
  max-inline-size: 100%;
  white-space: normal;
}
</style>
