<script setup lang="ts">
/**
 * An entry of the authority data (plan M3c D4): its name - a link to where its system shows it, in a new tab, where its
 * address is one of the system's own -, its id, by which it is told from others of that name, the release it is from and
 * its description, and what Wikipedia's article about it says, as that one's words (ArticleIntroduction). All of it is
 * shown as text.
 */
import { computed } from "vue";

import type { AlignmentSystem, Introduction } from "@/api";
import { entryAddress, entryId } from "@/alignmentWords";
import AppIcon from "@/components/AppIcon.vue";
import ArticleIntroduction from "@/components/ArticleIntroduction.vue";
import { t } from "@/i18n/de";

const props = defineProps<{ system: AlignmentSystem; iri: string; label: string; version: string; description?: string | null; /** What it is told by where its address says no id. */ code?: string | null; /** The id of its name, to name a button by. */ nameId?: string; introduction?: Introduction | null; /** What it is to the concept, as far as its introduction goes by that. */ relation?: string }>();

const address = computed(() => entryAddress(props.system, props.iri));
const release = computed(() => {
  const words = { system: t(`alignments.systems.${props.system}`), version: props.version };
  const id = props.code ?? entryId(props.system, props.iri);
  return id ? t("alignments.item.versionOf", { ...words, id }) : t("alignments.item.version", words);
});
</script>

<template>
  <div class="alignment-entry">
    <p class="alignment-entry__name">
      <a v-if="address" class="section-link" :href="address" target="_blank" rel="noopener noreferrer">
        <bdi :id="nameId">{{ label }}</bdi> <AppIcon name="newTab" /> <span class="visually-hidden">{{ t("alignments.item.newTab") }}</span>
      </a>
      <bdi v-else :id="nameId">{{ label }}</bdi>
    </p>
    <p class="alignment-entry__fact">{{ release }}</p>
    <p v-if="description"><bdi>{{ description }}</bdi></p>
    <ArticleIntroduction v-if="introduction" :introduction="introduction" :relation="relation" />
  </div>
</template>

<style scoped>
.alignment-entry {
  display: grid;
  gap: var(--space-0);
  justify-items: start;
  min-inline-size: 0;
  max-inline-size: var(--reading-width);
}

.alignment-entry p {
  min-inline-size: 0;
  max-inline-size: 100%;
  margin: 0;
  overflow-wrap: anywhere;
}

.alignment-entry__name {
  font-weight: 600;
}

.alignment-entry__fact {
  color: var(--text-muted);
  font-size: var(--step--1);
}
</style>
