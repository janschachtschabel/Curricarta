<script setup lang="ts">
/**
 * A frozen document's publication to every account, on its page (plan M4v A5; backend app/api/publication.py): whether
 * it is published, what others see of it - by the rights of its entry, read here, and said ahead of the button - and
 * the way to publish it or to take that back. An editor publishes, but no upload of another account's: that one's to
 * publish, which stands in the button's place. Who takes it back the server says (`may_withdraw`). Neither is asked
 * about first: both may be done again. Done, the page is handed the document as it then stands (`changed`), it is said,
 * and the keyboard goes to the heading, the button having gone.
 *
 * The rights told are sent along: where they are others by now nothing is published, they are read again, and it is
 * the editor's to press anew. A button that came in another's place, or beside other words, takes no press meant for
 * what stood there before: none of a double click, no key held down, none for a moment.
 */
import { computed, nextTick, onMounted, ref, useId, watch } from "vue";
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
const missing = ref(false);
const { shown: source, failure, load, retry } = useSectionReading(
  async () => {
    missing.value = false;
    try {
      return await getSource(props.document.source_id);
    } catch (error) {
      missing.value = error instanceof ApiError && error.status === 404;
      throw error;
    }
  },
  t("documents.page.source.failed"),
  heading,
);
const isAnothers = computed(() => source.value !== null && !source.value.mine && BROUGHT.has(source.value.provenance));
/** What others see of it, a sentence each. */
const seen = computed(() => {
  const entry = source.value;
  if (!entry) return [];
  const open = OPEN.has(entry.rights_status);
  const rights = word(messages.sources.rights, entry.rights_status);
  const file = entry.mine && BROUGHT.has(entry.provenance) ? "seenOwnFile" : "seenFile";
  return [
    t(`documents.page.publication.${open ? "seenWhole" : "seenOutline"}`, { rights }),
    t("documents.page.publication.seenContent"),
    t("documents.page.publication.seenInterpretation"),
    ...(open ? [t(`documents.page.publication.${file}`)] : []),
  ];
});
const standing = computed(() => {
  if (published.value) return t("documents.page.publication.published", { date: dateFormat.format(new Date(published.value)) });
  return t(props.document.own ? "documents.page.publication.unpublishedOwn" : "documents.page.publication.unpublished");
});
/** The entry is none the account sees: an answer, which no retry changes (as DocumentSource has it). */
const unseen = computed(() => failure.value !== null && missing.value);

const id = useId();
const busy = ref(false);
const problem = ref<Notice | null>(null);
const status = ref("");

function refused(error: unknown, failed: string): Notice {
  const code = error instanceof ApiError ? error.code : undefined;
  // that nothing was published, and why
  if (code === "rights_changed") return failureNotice(error, failed);
  // elsewhere the code says to go on editing the draft
  const words = code === "not_frozen" ? t("documents.page.publication.notFrozen") : refusalText(code);
  return words ? { text: words, failed: true } : failureNotice(error, failed);
}

/** How long what came in another's place takes no press: longer than two clicks of one double click are apart. */
const SETTLE_MS = 600;
let changedAt = -Infinity;

/** Whether a press may be meant for what stood there before. */
const stray = (event: MouseEvent) => event.detail > 1 || performance.now() - changedAt < SETTLE_MS;

/** A key held down sends a click with each repeat. */
function keyed(event: KeyboardEvent): void {
  if (event.repeat) event.preventDefault();
}

/** The rights are others than those told: read again, what was told gone meanwhile and the button with it. */
async function readRights(): Promise<void> {
  source.value = null;
  await load();
  changedAt = performance.now();
  await nextTick();
  if (focusIsFree()) heading.value?.focus();
}

async function act(event: MouseEvent, what: () => Promise<CurriculumDocument>, done: string, failed: string): Promise<void> {
  if (busy.value || stray(event)) return; // the button stays focusable while busy, so it can be pressed again
  busy.value = true;
  problem.value = null;
  try {
    const now = await what();
    status.value = sayAnew(status.value, done);
    emit("changed", now);
  } catch (error) {
    problem.value = refused(error, failed);
    if (error instanceof ApiError && error.code === "rights_changed") await readRights();
  }
  busy.value = false;
}

function publish(event: MouseEvent): void {
  const told = source.value?.rights_status;
  if (!told) return;
  void act(
    event,
    () => publishDocument(props.document.id, told),
    t("documents.page.publication.publishedSaid"),
    t("documents.page.publication.publishFailed"),
  );
}

const withdraw = (event: MouseEvent) =>
  act(
    event,
    async () => {
      await withdrawDocument(props.document.id);
      return { ...props.document, published_at: null, may_withdraw: false };
    },
    t("documents.page.publication.withdrawnSaid"),
    t("documents.page.publication.withdrawFailed"),
  );

// the button pressed went with how the document stood
watch(published, async () => {
  changedAt = performance.now();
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
    <p :id="`${id}-standing`">{{ standing }}</p>
    <p v-if="!published && !isEditor()">{{ t("documents.page.publication.byEditors") }}</p>
    <template v-else>
      <p v-if="!source && unseen">{{ t("documents.page.source.hidden") }}</p>
      <ErrorState
        v-else-if="failure && !source"
        :message="failure.text"
        :reason="failure.reason"
        :explanation="failure.explanation"
        @retry="retry()"
      />
      <LoadingState v-else-if="!source" quiet :label="t('documents.page.publication.loading')" />
      <p v-else-if="!published && isAnothers">{{ t("refusals.private_entry") }}</p>
      <template v-else>
        <ul :id="`${id}-seen`" class="publication__seen" data-test="seen">
          <li v-for="words in seen" :key="words">{{ words }}</li>
        </ul>
        <RouterLink :to="{ name: 'source', params: { id: document.source_id } }">{{ t("documents.page.publication.toSource") }}</RouterLink>
      </template>
    </template>
    <p v-if="published && !document.may_withdraw && !isEditor()">{{ t("documents.page.publication.withdrawnByEditors") }}</p>
    <p v-if="problem" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
    <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
    <button
      v-if="published && document.may_withdraw"
      type="button"
      class="btn secondary"
      data-test="withdraw"
      :aria-describedby="`${id}-standing`"
      :aria-disabled="busy || undefined"
      @keydown.enter="keyed"
      @click="withdraw"
    >
      {{ t("documents.page.publication.withdraw") }}
    </button>
    <button
      v-else-if="!published && isEditor() && source && !isAnothers"
      type="button"
      class="btn primary"
      data-test="publish"
      :aria-describedby="`${id}-seen`"
      :aria-disabled="busy || undefined"
      @keydown.enter="keyed"
      @click="publish"
    >
      {{ t("documents.page.publication.publish") }}
    </button>
    <!-- always in the section, so its first words are read out -->
    <p class="visually-hidden" role="status">{{ status }}</p>
  </section>
</template>

<style scoped>
.publication {
  display: grid;
  gap: var(--space-2);
  justify-items: start;
}

.publication h2,
.publication p,
.publication__seen {
  margin: 0;
}

.publication__seen {
  display: grid;
  gap: var(--space-1);
  padding-inline-start: var(--space-3);
}

.publication p,
.publication__seen {
  max-width: var(--reading-width);
}
</style>
