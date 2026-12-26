<script setup lang="ts">
/**
 * The curricula a search in the wording found (plan M4 A5; SearchView.vue): each by its title, the way to its page,
 * with what tells it from another, how many of its sections hold the words, and the first of them - each the way to
 * its place in the tree, with an excerpt where the wording is told.
 */
import { ref } from "vue";
import { RouterLink } from "vue-router";

import type { FoundDocument } from "@/api";
import HitText from "@/components/HitText.vue";
import { ROW_PARAM } from "@/documentTree";
import { messages, t } from "@/i18n/de";
import { outdatedTexts } from "@/outdatedWords";
import { word } from "@/registerWords";

defineProps<{ documents: FoundDocument[] }>();
const emit = defineEmits<{ /** Gone to what this link leads to. */ leave: [hit: string] }>();

/** Opened in a tab or window of its own, the search is not left. */
function leave(event: MouseEvent, hit: string): void {
  if (!(event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)) emit("leave", hit);
}

const list = ref<HTMLUListElement | null>(null);
/** The document at `index`, as drawn: where the keyboard goes after "Weitere laden". */
defineExpose({
  item: (index: number) => list.value?.children[index] as HTMLElement | undefined,
  /** The link it was left by. */
  link: (hit: string) => [...(list.value?.querySelectorAll<HTMLElement>("[data-hit]") ?? [])].find(({ dataset }) => dataset.hit === hit),
});

/** An owner is told every published revision of theirs: the later ones are named. */
const revisionOf = ({ revision }: FoundDocument) => (revision > 1 ? t("wordingSearch.hit.revision", { revision }) : "");

function factsOf(one: FoundDocument): string[] {
  const regions = one.regions.map((code) => word(messages.sources.countries, code)).join(", ");
  return [regions, one.sector ? word(messages.documents.sectors, one.sector) : "", one.issuer ?? "", one.edition ?? "", revisionOf(one)].filter(Boolean);
}

function countOf(one: FoundDocument): string {
  const shown = one.first.length;
  return shown < one.sections ? t("wordingSearch.hit.firstOf", { shown, count: one.sections }) : t("wordingSearch.hit.sections", { count: one.sections });
}
</script>

<template>
  <!-- role: list-style none takes it from a list in Safari -->
  <ul ref="list" class="hits" role="list">
    <!-- tabindex -1: a target for the focus after "Weitere laden", outside the tab order -->
    <li v-for="one in documents" :key="one.id" class="hits__item" tabindex="-1">
      <h3 class="hits__title">
        <RouterLink :to="{ name: 'document', params: { id: one.id } }" :data-hit="one.id" @click="leave($event, one.id)"><bdi>{{ one.title || t("wordingSearch.hit.untitled") }}</bdi></RouterLink>
      </h3>
      <p class="hits__facts">
        <bdi v-for="fact in factsOf(one)" :key="fact" class="hits__fact">{{ fact }}</bdi>
        <span v-if="one.state !== 'published'" class="status-badge neutral">{{ t(`wordingSearch.hit.${one.state}`) }}</span>
        <span v-for="how in outdatedTexts(one)" :key="how" class="status-badge neutral">{{ how }}</span>
      </p>
      <p class="hits__count">
        {{ countOf(one) }}<template v-if="!one.wording_searched"> ({{ t("wordingSearch.hit.titlesOnly") }})</template>
      </p>
      <ul class="hits__sections" role="list">
        <li v-for="section in one.first" :key="section.node_id" data-test="section">
          <RouterLink
            class="hits__section"
            :to="{ name: 'documentTree', params: { id: one.id }, query: { [ROW_PARAM]: `node:${section.node_id}` } }"
            :data-hit="`${one.id}/${section.node_id}`"
            @click="leave($event, `${one.id}/${section.node_id}`)"
          >
            <HitText v-if="section.title.length" :pieces="section.title" />
            <template v-else>{{ t("wordingSearch.hit.untitledSection") }}</template>
          </RouterLink>
          <p v-if="section.excerpt.length" class="hits__excerpt" data-test="excerpt"><HitText :pieces="section.excerpt" /></p>
        </li>
      </ul>
    </li>
  </ul>
</template>

<style scoped>
.hits,
.hits__sections {
  margin: 0;
  padding: 0;
  list-style: none;
}

.hits {
  display: grid;
  /* minmax(0, …): a long word breaks rather than widen the page */
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-3);
}

.hits__item {
  max-width: var(--reading-width);
  padding-block-end: var(--space-3);
  border-block-end: 1px solid var(--border);
  overflow-wrap: anywhere;
}

.hits__item:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: 4px;
}

.hits__title {
  margin: 0;
  /* a heading's own rule breaks words too, but not before they widened the link's box */
  overflow-wrap: anywhere;
  font-size: var(--step-1);
}

/* Targets of 24 px of their own (WCAG 2.5.8). */
.hits__title a,
.hits__section {
  display: inline-block;
  padding-block: calc(var(--space-0) / 2);
}

.hits__facts,
.hits__count {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--step--1);
}

.hits__facts {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0 var(--space-2);
}

.hits__sections {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-1);
  margin-block-start: var(--space-1);
  padding-inline-start: var(--space-2);
  border-inline-start: 3px solid var(--border);
}

.hits__excerpt {
  margin: 0;
}
</style>
