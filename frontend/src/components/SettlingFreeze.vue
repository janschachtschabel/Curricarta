<script setup lang="ts">
/**
 * The question before rows are frozen and published (plan M4 A2): how many, the first by name, that a freeze cannot be
 * taken back, and how many hold statements nobody has looked at - told, no bar. The keyboard starts on the way out.
 * One that is frozen already is asked about alone (`publish`), with its past and its rights.
 */
import { computed } from "vue";

import type { SettlingRow } from "@/api";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { messages, t } from "@/i18n/de";
import { opensWording } from "@/publicationWords";
import { doubtTexts, titleOf } from "@/settlingWords";

const props = defineProps<{ rows: SettlingRow[]; publish?: boolean }>();
const emit = defineEmits<{ confirm: []; cancel: [] }>();

const NAMED = 5;
const count = computed(() => props.rows.length);
const named = computed(() => props.rows.slice(0, NAMED));
const unseen = computed(() => props.rows.filter(({ statements }) => statements.looked_at < statements.all).length);
/** Of the one to be published. */
const past = computed(() => {
  const [row] = props.rows;
  const rights = messages.sources.rights[row.rights_status];
  return [...doubtTexts(row), t(opensWording(row.rights_status) ? "documents.page.publication.seenWhole" : "documents.page.publication.seenOutline", { rights })];
});
</script>

<template>
  <ConfirmDialog
    v-if="publish"
    :title="t('settling.publish.title')"
    :message="t('settling.publish.message')"
    :confirm-label="t('settling.publish.go')"
    :danger="false"
    described-by="settling-asked"
    @confirm="emit('confirm')"
    @cancel="emit('cancel')"
  >
    <div id="settling-asked" class="asked">
      <p><bdi>{{ titleOf(rows[0]) }}</bdi></p>
      <p v-for="words in past" :key="words">{{ words }}</p>
    </div>
  </ConfirmDialog>
  <ConfirmDialog
    v-else
    :title="t('settling.freeze.title', { count })"
    :message="t('settling.freeze.irrevocable')"
    :confirm-label="t('settling.freeze.go')"
    described-by="settling-asked"
    @confirm="emit('confirm')"
    @cancel="emit('cancel')"
  >
    <div id="settling-asked" class="asked">
      <p>{{ t("settling.freeze.published", { count }) }}</p>
      <p>
        <template v-if="unseen">{{ t("settling.freeze.unseen", { count: unseen }) }}</template>
        <template v-else>{{ t("settling.freeze.allSeen") }}</template>
      </p>
      <p>{{ t("settling.freeze.which") }}</p>
      <ul>
        <li v-for="row in named" :key="row.id"><bdi>{{ titleOf(row) }}</bdi></li>
      </ul>
      <p v-if="count > NAMED">{{ t("settling.freeze.andMore", { count: count - NAMED }) }}</p>
    </div>
  </ConfirmDialog>
</template>

<style scoped>
.asked {
  display: grid;
  gap: var(--space-1);
  margin-block-end: var(--space-3);
  overflow-wrap: anywhere;
}

.asked p,
.asked ul {
  margin: 0;
}

.asked ul {
  padding-inline-start: var(--space-3);
}
</style>
