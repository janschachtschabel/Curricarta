<script setup lang="ts">
/**
 * What stands beside each decomposition and each link of an interpretation (plan M3b H1), and each occupation: in words whether a machine
 * made it and a person checked it, whether it is outdated, and how sure the machine was. The icon and the tones only
 * underline the words.
 */
import { computed } from "vue";

import type { ConceptLink } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import { t } from "@/i18n/de";
import { byPerson, madeWords } from "@/interpretationWords";
import { REVIEW_TONES, statusOf } from "@/reviewStatus";

const props = defineProps<{ row: Pick<ConceptLink, "origin" | "review_status" | "confidence"> & { stale?: boolean } }>();

const tone = computed(() => REVIEW_TONES[statusOf(props.row.review_status) ?? "proposed"]);
</script>

<template>
  <p class="marks">
    <span class="status-badge marks__badge" :class="tone"><AppIcon v-if="!byPerson(row)" name="machine" /> {{ madeWords(row) }}</span>
    <span v-if="row.stale" class="status-badge warning marks__badge">{{ t("interpretation.marks.stale") }}</span>
    <span v-if="row.confidence" class="marks__confidence">
      {{ t("interpretation.marks.confidence", { level: t(`interpretation.marks.levels.${row.confidence}`) }) }}
    </span>
  </p>
</template>

<style scoped>
.marks {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-0) var(--space-1);
  margin: 0;
}

/* A sentence, not a word: it wraps where the panel is narrow. */
.marks__badge {
  white-space: normal;
}

.marks__confidence {
  color: var(--text-muted);
  font-size: var(--step--1);
}
</style>
