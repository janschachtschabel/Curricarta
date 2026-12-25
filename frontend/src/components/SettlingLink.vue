<script setup lang="ts">
/**
 * To a curriculum's own page from the editors' list (plan M4 A2): in a new tab, since what is chosen and written goes
 * with this one. opener: signed in there, as in ConceptPassages.
 */
import { RouterLink } from "vue-router";

import AppIcon from "@/components/AppIcon.vue";
import { t } from "@/i18n/de";

defineProps<{ id: string }>();
</script>

<template>
  <RouterLink :to="{ name: 'document', params: { id } }" target="_blank" rel="opener">
    <bdi><slot /></bdi> <AppIcon name="newTab" /><span class="visually-hidden">{{ t("settling.newTab") }}</span>
  </RouterLink>
</template>
