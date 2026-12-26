<script setup lang="ts">
/**
 * That another took this curriculum's place, at the top of its page (plan M4; outdatedWords.ts), with the way to the
 * one that counts now. Nothing for one that does.
 */
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { CurriculumDocument } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import { LOCALE, t } from "@/i18n/de";
import { currentWords, outdatedTexts } from "@/outdatedWords";

const props = defineProps<{ document: CurriculumDocument }>();

const how = computed(() => new Intl.ListFormat(LOCALE).format(outdatedTexts(props.document)));
</script>

<template>
  <div v-if="how" class="page-notice outdated" data-test="outdated">
    <p class="page-notice__text">
      <AppIcon name="warning" /> <strong>{{ t("outdated.notice", { how }) }}</strong>
      <template v-if="document.current">
        {{ " " }}
        <RouterLink :to="{ name: 'document', params: { id: document.current.id } }">{{ currentWords(document.current) }}</RouterLink>
      </template>
    </p>
  </div>
</template>

<style scoped>
.outdated {
  max-width: var(--reading-width);
  margin-block-end: var(--space-2);
  overflow-wrap: anywhere;
}
</style>
