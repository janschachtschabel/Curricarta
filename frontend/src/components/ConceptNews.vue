<script setup lang="ts">
/**
 * What others brought into a proposed concept since the editor had it before them (plan M3b H2; ConceptGroupItem.vue):
 * how much of it, and - once a press showed it at its places - that nothing is decided yet. The keyboard goes here then.
 */
import { computed } from "vue";

import type { News } from "@/conceptProposals";
import { t } from "@/i18n/de";

const props = defineProps<{ id: string; news: News[]; unread: boolean }>();

const added = computed(() => props.news.filter(({ kind }) => kind === "added").length);
const changed = computed(() => props.news.length - added.value);
</script>

<template>
  <div v-if="news.length" :id="id" class="page-notice concept-news" tabindex="-1">
    <p v-if="added">{{ t("conceptReview.item.added", { count: added }) }}</p>
    <p v-if="changed">{{ t("conceptReview.item.changed", { count: changed }) }}</p>
    <p v-if="!unread">{{ t("conceptReview.item.look") }}</p>
  </div>
</template>

<style scoped>
.concept-news p {
  margin: 0;
}
</style>
