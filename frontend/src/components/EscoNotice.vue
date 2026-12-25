<script setup lang="ts">
/** The sentence ESCO asks for in just these words, wherever its entries are shown or searched (plan M3c D4, M3d A2). */
import { t } from "@/i18n/de";
</script>

<template>
  <p>
    {{ t("alignments.sources.esco") }} <span lang="en">{{ t("alignments.sources.escoNotice") }}</span>
  </p>
</template>
