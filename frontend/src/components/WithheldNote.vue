<script setup lang="ts">
/**
 * Said once at the top of a published curriculum's page and tree to who is not told its wording (plan M4v A5): that it
 * is withheld, what is shown all the same, and the way to the original where there is one. Below, each place the
 * wording would stand says so in two words (`documents.withheld.short`).
 */
import type { CurriculumDocument } from "@/api";
import OriginalLink from "@/components/OriginalLink.vue";
import { t } from "@/i18n/de";
import { isWebAddress } from "@/readableAddress";

defineProps<{ document: Pick<CurriculumDocument, "wording" | "origin_url"> }>();
</script>

<template>
  <p v-if="document.wording !== 'full'" class="withheld-note" data-test="withheld">
    <template v-if="isWebAddress(document.origin_url)">{{ t("documents.withheld.noteOriginal") }}</template>
    <template v-else>{{ t("documents.withheld.note") }}</template>
    <OriginalLink :address="document.origin_url" />
  </p>
</template>

<style scoped>
.withheld-note {
  max-width: var(--reading-width);
  margin: 0;
}
</style>
