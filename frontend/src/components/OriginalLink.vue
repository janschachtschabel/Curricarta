<script setup lang="ts">
/**
 * The way to a curriculum's original, in a new tab and only on a click (plan M4v A5). Nothing where no public address
 * is known, or what the server names is none of the web's.
 */
import AppIcon from "@/components/AppIcon.vue";
import { t } from "@/i18n/de";
import { isWebAddress } from "@/readableAddress";

defineProps<{ address: string | null }>();
</script>

<template>
  <a v-if="isWebAddress(address)" class="section-link" :href="address" target="_blank" rel="noopener noreferrer">
    {{ t("documents.withheld.original") }} <AppIcon name="newTab" /> <span class="visually-hidden">{{ t("alignments.item.newTab") }}</span>
  </a>
</template>
