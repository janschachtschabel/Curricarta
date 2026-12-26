<script setup lang="ts">
/**
 * What goes with a document's work where another is set (plan M4 A4; WorkForm.vue): its check, and the edition it
 * supersedes, as one of its work before (backend app/db/document_meta.py). Said before it is sent.
 */
import { computed } from "vue";

import type { CurriculumDocument } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import { supersededWords } from "@/documentMeta";
import { t } from "@/i18n/de";

const props = defineProps<{ document: CurriculumDocument }>();

const superseded = computed(() => {
  const edition = props.document.supersedes;
  return edition ? t("documents.page.edition.workLetsGo", { edition: supersededWords(edition) }) : "";
});
</script>

<template>
  <div class="work-let-go">
    <p><AppIcon name="warning" /> {{ t("documents.page.edition.workOwesCheck") }}</p>
    <p v-if="superseded"><AppIcon name="warning" /> {{ superseded }}</p>
  </div>
</template>

<style scoped>
.work-let-go p {
  margin: 0;
  overflow-wrap: anywhere;
}
</style>
