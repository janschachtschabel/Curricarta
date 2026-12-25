<script setup lang="ts">
/**
 * What stands in a document's place on its page and its tree's (DocumentView, DocumentTreeView) while there is none to
 * show: that it loads, that it is not to be seen and where the others are, that its content is closed (`closed`), or
 * that it did not load, to be read again. The keyboard is brought to what says that it is gone (`focus`).
 */
import { ref } from "vue";
import { RouterLink } from "vue-router";

import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import { t } from "@/i18n/de";
import type { Notice } from "@/notice";

defineProps<{ loading: boolean; missing: boolean; closed?: boolean; failure: Notice | null }>();
const emit = defineEmits<{ retry: [] }>();

const gone = ref<InstanceType<typeof EmptyState> | null>(null);
defineExpose({ focus: () => gone.value?.focus() });
</script>

<template>
  <LoadingState v-if="loading" />
  <EmptyState v-else-if="missing" ref="gone" :level="2" :title="t('documents.page.notFoundTitle')" :body="t('documents.page.notFoundBody')">
    <RouterLink :to="{ name: 'documents' }">{{ t("documents.page.toCurricula") }}</RouterLink>
  </EmptyState>
  <!-- no retry: none changes whose content it is -->
  <EmptyState v-else-if="closed" ref="gone" :level="2" :title="t('conversionPage.hiddenTitle')" :body="t('refusals.file_hidden')" />
  <ErrorState
    v-else-if="failure"
    :message="failure.text"
    :reason="failure.reason"
    :explanation="failure.explanation"
    @retry="emit('retry')"
  />
</template>
