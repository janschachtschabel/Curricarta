<script setup lang="ts">
/**
 * The question before rows are frozen and published (plan M4 A2): how many, which - the first by name, the others
 * to be opened -, what others will see by the rights of each, that a freeze cannot be
 * taken back, how many hold statements nobody has looked at, and
 * which name another country than their work - told, no bar. The keyboard starts on the way out.
 * One that is frozen already is asked about alone (`publish`), with its past and its rights.
 */
import { computed } from "vue";

import type { RightsStatus, SettlingRow } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { messages, t } from "@/i18n/de";
import { opensWording } from "@/publicationWords";
import { atOddsText, doubtTexts, titleOf } from "@/settlingWords";

const props = defineProps<{ rows: SettlingRow[]; publish?: boolean }>();
const emit = defineEmits<{ confirm: []; cancel: [] }>();

const NAMED = 5;
const count = computed(() => props.rows.length);
const named = computed(() => props.rows.slice(0, NAMED));
const rest = computed(() => props.rows.slice(NAMED));
const nameOf = (row: SettlingRow): string => (row.revision > 1 ? t("settling.freeze.revision", { title: titleOf(row), revision: row.revision }) : titleOf(row));
const unseen = computed(() => props.rows.filter(({ statements }) => statements.looked_at < statements.all).length);
function seenWith(status: RightsStatus): string {
  const rights = messages.sources.rights[status];
  return t(opensWording(status) ? "documents.page.publication.seenWhole" : "documents.page.publication.seenOutline", { rights });
}
/** Of the one to be published. */
const past = computed(() => {
  const [row] = props.rows;
  return [...doubtTexts(row), seenWith(row.rights_status)];
});
/** Those whose IRI is going to name another country than they do. */
const elsewhere = computed(() => props.rows.filter(({ at_odds }) => at_odds.length));
/** What others will see, by the rights among those chosen. */
const seen = computed(() =>
  [...new Set(props.rows.map((row) => row.rights_status))].map((status) =>
    t("settling.freeze.seen", { count: props.rows.filter((row) => row.rights_status === status).length, seen: seenWith(status) }),
  ),
);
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
      <p><bdi>{{ nameOf(rows[0]) }}</bdi></p>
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
      <p v-for="words in seen" :key="words">{{ words }}</p>
      <p>
        <template v-if="unseen && count === 1">{{ t("settling.freeze.unseenOne") }}</template>
        <template v-else-if="unseen">{{ t("settling.freeze.unseen", { count: unseen }) }}</template>
        <template v-else>{{ t("settling.freeze.allSeen") }}</template>
      </p>
      <div v-if="elsewhere.length" data-test="elsewhere">
        <p><AppIcon name="warning" /> {{ t("settling.freeze.elsewhere", { count: elsewhere.length }) }}</p>
        <ul>
          <li v-for="row in elsewhere" :key="row.id"><bdi>{{ nameOf(row) }}</bdi>: {{ atOddsText(row) }}</li>
        </ul>
      </div>
      <p>{{ t("settling.freeze.which") }}</p>
      <ul>
        <li v-for="row in named" :key="row.id"><bdi>{{ nameOf(row) }}</bdi></li>
      </ul>
      <details v-if="rest.length">
        <summary>{{ t("settling.freeze.andMore", { count: rest.length }) }}</summary>
        <ul>
          <li v-for="row in rest" :key="row.id"><bdi>{{ nameOf(row) }}</bdi></li>
        </ul>
      </details>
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
