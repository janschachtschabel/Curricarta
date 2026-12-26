<script setup lang="ts">
/**
 * A frozen document's publication to every account, on its page (plan M4v A5; backend app/api/publication.py): whether
 * it is published, what others see of it - by the rights of its entry, read here, and said ahead of the button - and
 * the way to publish it or to take that back. An editor publishes, but no upload of another account's: that one's to
 * publish, which stands in the button's place. Who takes it back the server says (`may_withdraw`). Neither is asked
 * about first: both may be done again; who takes it back and could not give it again is told so ahead of the button.
 * Where the answer is lost the document is read again, and what is said is how it stands (answerLost.ts). Done, the
 * page is handed the document as it then stands (`changed`), it is said, and the keyboard goes to the heading, the
 * button having gone. Not published itself, it names the revision of its IRI that is, which every account goes on
 * reading.
 *
 * The rights told are sent along: where they are others by now nothing is published, they are read again, and it is
 * the editor's to press anew. A button that came in another's place, or beside other words, takes no press meant for
 * what stood there before: none of a double click, no key held down, none for a moment.
 */
import { computed, nextTick, onMounted, ref, useId, watch } from "vue";
import { RouterLink } from "vue-router";

import { ApiError, getDocument, getSource, listDocuments, publishDocument, withdrawDocument, type CurriculumDocument } from "@/api";
import { answerLost } from "@/answerLost";
import AppIcon from "@/components/AppIcon.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import { toldOf } from "@/documentReading";
import { revisionsOf } from "@/documentRevision";
import { focusIsFree } from "@/focusRescue";
import { LOCALE, t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { isAnothers, isOwn, seenBy } from "@/publicationWords";
import { refusalText } from "@/refusals";
import { useSectionReading } from "@/sectionReading";
import { isEditor } from "@/session";
import { useStrayPress } from "@/strayPress";

const props = defineProps<{ document: CurriculumDocument }>();
const emit = defineEmits<{ changed: [document: CurriculumDocument]; /** The entry's rights are others than the page was told. */ rights: [] }>();

const dateFormat = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium" });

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
const anothers = computed(() => source.value !== null && isAnothers(source.value));
/** What others see of it, a sentence each. */
const seen = computed(() =>
  source.value ? [...seenBy(source.value, source.value.rights_status), t("documents.page.publication.rightsFollow")] : [],
);
/** To the entry: for an editor to the form that sets its rights status (SourceRights.vue). */
const way = computed(() => ({ name: "source", params: { id: props.document.source_id }, hash: isEditor() ? "#source-rights" : "" }));
/** Whose it is to publish, where it is not the reader's. */
const whose = computed(() => {
  if (!source.value || published.value) return null;
  if (anothers.value) return t("refusals.private_entry");
  if (isEditor()) return null;
  return t(isOwn(source.value) ? "documents.page.publication.byYou" : "documents.page.publication.byEditors");
});
/** Said of taking it back to who could not publish it again. */
const notAgain = computed(() => {
  if (unknown.value || !published.value || !props.document.may_withdraw) return null;
  if (!isEditor()) return t("documents.page.publication.notAgainByYou");
  return anothers.value ? t("documents.page.publication.notAgainByEditors") : null;
});
const standing = computed(() => {
  if (published.value) return t("documents.page.publication.published", { date: dateFormat.format(new Date(published.value)) });
  return t(props.document.own ? "documents.page.publication.unpublishedOwn" : "documents.page.publication.unpublished");
});
/** The latest published revision of its IRI, where it is another. */
const other = ref<number | null>(null);
watch(
  () => offered.value && !published.value && props.document.id,
  async (asked) => {
    other.value = null;
    if (!asked) return;
    // not read, nothing is said of others: what is said of this one is so all the same
    const documents = await listDocuments(props.document.source_id).catch(() => []);
    if (published.value || props.document.id !== asked) return;
    other.value = revisionsOf(documents, props.document).find((one) => one.id !== asked && one.published_at)?.revision ?? null;
  },
  { immediate: true },
);
/** The entry is none the account sees: an answer, which no retry changes (as DocumentSource has it). */
const unseen = computed(() => failure.value !== null && missing.value);

const id = useId();
const busy = ref(false);
const problem = ref<Notice | null>(null);
const status = ref("");
const unknown = ref(false);

function refused(error: unknown, failed: string): Notice {
  const code = error instanceof ApiError ? error.code : undefined;
  // that nothing was published, and why
  if (code === "rights_changed") return failureNotice(error, failed);
  // elsewhere the code says to go on editing the draft
  const words = code === "not_frozen" ? t("documents.page.publication.notFrozen") : refusalText(code);
  return words ? { text: words, failed: true } : failureNotice(error, failed);
}

/** Whether a press may be meant for what stood there before. */
const { replaced, stray } = useStrayPress();

/** A key held down sends a click with each repeat. */
function keyed(event: KeyboardEvent): void {
  if (event.repeat) event.preventDefault();
}

/** The rights are others than those told: read again, what was told gone meanwhile and the button with it. */
async function readRights(): Promise<void> {
  source.value = null;
  emit("rights");
  await load();
  replaced();
  await nextTick();
  if (focusIsFree()) heading.value?.focus();
}

/** Neither published nor not: nothing else is said of it, nor offered. */
async function notKnown(): Promise<void> {
  unknown.value = true;
  problem.value = { text: t("documents.page.publication.unknown"), failed: true };
  await nextTick();
  if (focusIsFree()) heading.value?.focus();
}

async function act(event: MouseEvent, what: () => Promise<CurriculumDocument>, done: string, failed: string): Promise<void> {
  if (busy.value || stray(event)) return; // the button stays focusable while busy, so it can be pressed again
  const before = Boolean(published.value);
  const tell = (now: CurriculumDocument): void => {
    status.value = sayAnew(status.value, done);
    emit("changed", now);
  };
  busy.value = true;
  problem.value = null;
  unknown.value = false;
  try {
    tell(await what());
  } catch (error) {
    const lost = answerLost(error);
    // refused, too, may be the browser's repeat of a request whose answer was lost: the first may have been done
    const rightsChanged = error instanceof ApiError && error.code === "rights_changed";
    // how it stands by now; null: not to be read either
    const now = lost || rightsChanged ? await getDocument(props.document.id).catch(() => null) : undefined;
    if (now && Boolean(now.published_at) !== before) tell(now);
    else if (lost && now === null) await notKnown();
    else problem.value = refused(error, failed);
    if (rightsChanged) await readRights();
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

// read anew by the page, it is known again
watch(
  () => props.document,
  () => {
    if (!unknown.value) return;
    unknown.value = false;
    problem.value = null;
    replaced();
  },
);
// the button pressed went with how the document stood
watch(published, async () => {
  replaced();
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
    <p v-if="!unknown" :id="`${id}-standing`">{{ standing }}</p>
    <p v-if="other !== null && !unknown" data-test="other-revision">{{ t("documents.page.publication.otherPublished", { revision: other }) }}</p>
    <p v-if="!source && unseen">{{ t("documents.page.source.hidden") }}</p>
    <ErrorState
      v-else-if="failure && !source"
      :message="failure.text"
      :reason="failure.reason"
      :explanation="failure.explanation"
      @retry="retry()"
    />
    <LoadingState v-else-if="!source" quiet :label="t('documents.page.publication.loading')" />
    <p v-else-if="whose">{{ whose }}</p>
    <template v-else>
      <ul :id="`${id}-seen`" class="publication__seen" data-test="seen">
        <li v-for="words in seen" :key="words">{{ words }}</li>
      </ul>
      <RouterLink :to="way">
        <template v-if="isEditor()">{{ t("documents.page.publication.toRights") }}</template>
        <template v-else>{{ t("documents.page.publication.toSource") }}</template>
      </RouterLink>
    </template>
    <p v-if="notAgain" :id="`${id}-again`">{{ notAgain }}</p>
    <p v-if="published && !document.may_withdraw && !isEditor()">{{ t("documents.page.publication.withdrawnByEditors") }}</p>
    <p v-if="problem" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
    <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
    <button
      v-if="published && document.may_withdraw && !unknown"
      type="button"
      class="btn secondary"
      data-test="withdraw"
      :aria-describedby="notAgain ? `${id}-standing ${id}-again` : `${id}-standing`"
      :aria-disabled="busy || undefined"
      @keydown.enter="keyed"
      @click="withdraw"
    >
      {{ t("documents.page.publication.withdraw") }}
    </button>
    <button
      v-else-if="!published && !unknown && isEditor() && source && !anothers"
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
