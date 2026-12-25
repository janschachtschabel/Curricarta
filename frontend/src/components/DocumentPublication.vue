<script setup lang="ts">
/**
 * A frozen document's publication to every account, on its page (plan M4v A5; backend app/api/publication.py): whether
 * it is published, what others see of it - by the rights of its entry, read here, and said ahead of the button - and
 * the way to publish it or to take that back. An editor publishes, but no upload of another account's: that one's to
 * publish, which stands in the button's place. Its owner takes it back too, without being an editor. Neither is asked
 * about first: both may be done again. Done, the page is handed the document as it then stands (`changed`), it is said,
 * and the keyboard goes to the heading, the button having gone.
 */
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { ApiError, getSource, publishDocument, withdrawDocument, type CurriculumDocument, type RightsStatus } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import { toldOf } from "@/documentReading";
import { focusIsFree } from "@/focusRescue";
import { LOCALE, messages, t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { refusalText } from "@/refusals";
import { word } from "@/registerWords";
import { useSectionReading } from "@/sectionReading";
import { isEditor } from "@/session";

const props = defineProps<{ document: CurriculumDocument }>();
const emit = defineEmits<{ changed: [document: CurriculumDocument] }>();

const dateFormat = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium" });
/** The rights that let others read the wording (backend app/db/access.py). */
const OPEN: ReadonlySet<RightsStatus> = new Set(["amtlich", "offen_lizenziert"]);
/** What an account brought in is that account's; the register's own entries are nobody's. */
const BROUGHT: ReadonlySet<string> = new Set(["upload", "url"]);

const offered = computed(() => toldOf(props.document).publication);
const published = computed(() => props.document.published_at);
const heading = ref<HTMLElement | null>(null);
const { shown: source, failure, load, retry } = useSectionReading(
  () => getSource(props.document.source_id),
  t("documents.page.source.failed"),
  heading,
);
const isAnothers = computed(() => source.value !== null && !source.value.mine && BROUGHT.has(source.value.provenance));
const seen = computed(() => {
  if (!source.value) return "";
  const rights = source.value.rights_status;
  return t(`documents.page.publication.${OPEN.has(rights) ? "seenWhole" : "seenOutline"}`, { rights: word(messages.sources.rights, rights) });
});

const busy = ref(false);
const problem = ref<Notice | null>(null);
const status = ref("");

function refused(error: unknown, failed: string): Notice {
  const code = error instanceof ApiError ? error.code : undefined;
  // elsewhere the code says to go on editing the draft
  const words = code === "not_frozen" ? t("documents.page.publication.notFrozen") : refusalText(code);
  return words ? { text: words, failed: true } : failureNotice(error, failed);
}

async function act(what: () => Promise<CurriculumDocument>, done: string, failed: string): Promise<void> {
  if (busy.value) return; // the button stays focusable while busy, so it can be pressed again
  busy.value = true;
  problem.value = null;
  try {
    const now = await what();
    status.value = sayAnew(status.value, done);
    emit("changed", now);
  } catch (error) {
    problem.value = refused(error, failed);
  }
  busy.value = false;
}

const publish = () =>
  act(() => publishDocument(props.document.id), t("documents.page.publication.publishedSaid"), t("documents.page.publication.publishFailed"));

const withdraw = () =>
  act(
    async () => {
      await withdrawDocument(props.document.id);
      return { ...props.document, published_at: null };
    },
    t("documents.page.publication.withdrawnSaid"),
    t("documents.page.publication.withdrawFailed"),
  );

// the button pressed went with how the document stood
watch(published, async () => {
  problem.value = null;
  await nextTick();
  if (status.value && focusIsFree()) heading.value?.focus();
});
// a document frozen while its page is open has its entry read then
watch(offered, (now) => {
  if (now && source.value === null) void load();
});
onMounted(() => {
  if (offered.value) void load();
});
</script>

<template>
  <section v-if="offered" class="publication" aria-labelledby="document-publication">
    <!-- tabindex -1: where the keyboard goes once the button pressed is gone -->
    <h2 id="document-publication" ref="heading" tabindex="-1">{{ t("documents.page.publication.heading") }}</h2>
    <p>
      {{
        published
          ? t("documents.page.publication.published", { date: dateFormat.format(new Date(published)) })
          : t("documents.page.publication.unpublished")
      }}
    </p>
    <p v-if="!published && !isEditor()">{{ t("documents.page.publication.byEditors") }}</p>
    <template v-else>
      <ErrorState
        v-if="failure && !source"
        :message="failure.text"
        :reason="failure.reason"
        :explanation="failure.explanation"
        @retry="retry()"
      />
      <LoadingState v-else-if="!source" quiet :label="t('documents.page.publication.loading')" />
      <p v-else-if="!published && isAnothers">{{ t("refusals.private_entry") }}</p>
      <div v-else data-test="seen" class="publication__seen">
        <p>
          {{ seen }}
          <RouterLink :to="{ name: 'source', params: { id: document.source_id } }">{{ t("documents.page.publication.toSource") }}</RouterLink>
        </p>
        <p>{{ t("documents.page.publication.seenInterpretation") }}</p>
      </div>
    </template>
    <p v-if="problem" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
    <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
    <button v-if="published" type="button" class="btn secondary" data-test="withdraw" :aria-disabled="busy || undefined" @click="withdraw">
      {{ t("documents.page.publication.withdraw") }}
    </button>
    <button
      v-else-if="isEditor() && source && !isAnothers"
      type="button"
      class="btn primary"
      data-test="publish"
      :aria-disabled="busy || undefined"
      @click="publish"
    >
      {{ t("documents.page.publication.publish") }}
    </button>
    <!-- always in the section, so its first words are read out -->
    <p class="visually-hidden" role="status">{{ status }}</p>
  </section>
</template>

<style scoped>
.publication,
.publication__seen {
  display: grid;
  gap: var(--space-2);
  justify-items: start;
}

.publication__seen {
  gap: var(--space-1);
}

.publication h2,
.publication p {
  margin: 0;
}

.publication p {
  max-width: var(--reading-width);
}
</style>
