<script setup lang="ts">
/**
 * A document's assessments, on its page (plan M3a J; backend GET /documents/{id}/assessments): each with its parts
 * under it (AssessmentItem), what it states in words by the labels its list and the values' form give. The
 * document's owner and the editors add one, edit one, add a part of one and take one away with its parts while the
 * document is open - one form at a time (AssessmentForm), a taking away asked first -, and set the levels at one as a
 * whole (ValueSection); the editors set the review status of one and of its levels (plan M3a L), said in words
 * that name it; saved, added, taken away, reviewed, the list is read again, and the keyboard, where nothing holds it,
 * goes to the section's heading; a form opened takes it, cancelled gives it back to the button that opened it. A
 * draft the document closed under stays, in words, to copy, a form without one goes; a draft open in a form the section
 * tells the page (`dirty`, its leave guard), and while a form is open each assessment stays where it is listed, though
 * another made it a part of one: its form stays with it. One gone with a reading under its form is said (goneRows.ts).
 * Closed, or another's, the section says why it is to read only. Read as sectionReading.ts reads: loading, a failure with a retry, content no longer the reader's said
 * apart; read again as the page's extraction moves on (`refresh`).
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { ApiError, dropAssessment, getAssessments, getForm, type Assessment, type Assessments, type Form } from "@/api";
import AssessmentForm from "@/components/AssessmentForm.vue";
import AssessmentItem from "@/components/AssessmentItem.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import { assessmentTitle, kindLabels, namesOf, partsOf, placeOf, subtreeOf, type ItemActions } from "@/assessmentWords";
import { useClosingSaid } from "@/closedDraft";
import { focusIsFree } from "@/focusRescue";
import { idsOf, useGoneRows } from "@/goneRows";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { refusalText } from "@/refusals";
import { reviewWords } from "@/rowReview";
import { labelsOf } from "@/scopeWords";
import { readIn, useSectionReading } from "@/sectionReading";
import { isEditor } from "@/session";

// `refresh`: bumped by the page as the extraction moves on, which may write the outline the assessments hang at;
// `frozen`: the page knows the document frozen
const props = defineProps<{ documentId: string; sector: string; refresh?: number; frozen?: boolean; reader?: boolean }>();
const emit = defineEmits<{ dirty: [open: boolean] }>();

const heading = ref<HTMLElement | null>(null);
// the values' form names the levels; without it the section still shows what the assessments say
const read = async (): Promise<[Assessments, Form | null]> =>
  Promise.all([getAssessments(props.documentId), getForm(props.sector).catch(() => null)]);
const { shown, failure, hidden, load, retry } = useSectionReading(read, t("documents.page.assessments.loadFailed"), heading);

const opened = ref<{ mode: "add" | "edit" | "part"; id: string | null } | null>(null);
// the forms holding a draft: `form`, and `values:<id>` - one stays where the document closes under it
const drafting = ref<ReadonlySet<string>>(new Set());
const dropping = ref<Assessment | null>(null);
const dropFailure = ref<Notice | null>(null);
const status = ref("");

// as a refused save gave it, shown until a reading catches up with it
const staled = ref<Record<string, Assessment>>({});
const listed = computed(() => {
  const found = readIn(shown.value?.[0] ?? null, props.frozen, hidden.value);
  const later = (one: Assessment) => (staled.value[one.id]?.revision > one.revision ? staled.value[one.id] : one);
  return found && { ...found, assessments: found.assessments.map(later) };
});
// where each is listed while a form is open or holds a draft
const places = ref<ReadonlyMap<string, string> | null>(null);
watch(
  () => opened.value !== null || drafting.value.size > 0,
  (open) => {
    places.value = open ? new Map(listed.value?.assessments.map((one) => [one.id, placeOf(one)])) : null;
  },
  { flush: "sync" },
);
const form = computed(() => shown.value?.[1] ?? null);
const parts = computed(() => partsOf(listed.value?.assessments ?? [], places.value));
// what is taken away with one: its parts, wherever they are shown
const trueParts = computed(() => partsOf(listed.value?.assessments ?? []));
const tops = computed(() => parts.value.get("") ?? []);
const names = computed(() => (listed.value ? namesOf(listed.value) : new Map<string, string>()));
const kinds = computed(() => (listed.value ? kindLabels(listed.value) : new Map<string, string>()));
const levels = computed(() => labelsOf(form.value));
const editable = computed(() => !!listed.value?.editable);
// the editors alone review, where the document is open (backend app/api/review.py)
const reviewable = computed(() => editable.value && isEditor());
// to who may edit them: the values' form did not come, so their levels cannot be edited now - said, with a retry
const formMissing = computed(() => {
  const some = editable.value && tops.value.length > 0;
  return some && form.value === null ? { text: t("documents.page.assessments.formFailed") } : null;
});
const readOnly = computed(() => {
  const found = listed.value;
  // hidden: the failed reading says it; who only reads is told nothing of editing
  if (!found || found.editable || hidden.value || props.reader) return null;
  return found.closed ? t(`documents.page.assessments.closed.${found.closed}`) : t("documents.page.assessments.readOnly");
});
const dropMessage = computed(() => {
  const one = dropping.value;
  if (!one) return "";
  const count = subtreeOf(one.id, trueParts.value).size - 1;
  return t("documents.page.assessments.dropMessage", { title: assessmentTitle(one), parts: count });
});

function draft(key: string, open: boolean): void {
  const now = new Set(drafting.value);
  if (open) now.add(key);
  else now.delete(key);
  drafting.value = now;
}

function say(words: string): void {
  status.value = sayAnew(status.value, words);
}

/** Read again; the keyboard, where nothing holds it - a form or a dialog went -, to the section's heading. */
async function reload(): Promise<void> {
  await load();
  await nextTick();
  if (focusIsFree()) heading.value?.focus();
}

/** Close the open form; cancelled, the keyboard back to the button that opened it, else to the heading. */
async function close(cancelled = false): Promise<void> {
  const was = opened.value;
  opened.value = null;
  draft("form", false);
  if (!cancelled || !was) return;
  await nextTick();
  const key = was.mode === "add" ? "add" : `${was.mode}:${was.id}`;
  const opener = heading.value?.closest("section")?.querySelector<HTMLElement>(`[data-opener="${key}"]`);
  (opener ?? heading.value)?.focus();
}

const actions: ItemActions = {
  open: (mode, id) => {
    opened.value = { mode, id };
  },
  drop: (assessment) => {
    dropFailure.value = null;
    dropping.value = assessment;
  },
  saved: (_assessment, added) => {
    void close();
    say(t(added ? "documents.page.assessments.added" : "documents.page.assessments.saved"));
    void reload();
  },
  // the list shows it as the refusal gave it, under the form that goes on from it
  stale: (current) => {
    staled.value = { ...staled.value, [current.id]: current };
  },
  changed: () => void load(),
  cancel: () => void close(true),
  dirty: draft,
  valuesSaved: () => void load(),
  gone: (id) => {
    draft(`values:${id}`, false);
    say(t("documents.page.assessments.gone"));
    void load();
  },
  formGone: () => {
    void close();
    say(t("documents.page.assessments.gone"));
    void reload();
  },
  reviewed: (done, _key, words) => {
    say(words ?? reviewWords(done));
    if (done.outcome !== "refused") void load();
  },
};

async function confirmDrop(): Promise<void> {
  const one = dropping.value;
  if (!one) return;
  try {
    await dropAssessment(one.id, one.revision);
    dropping.value = null;
    for (const id of subtreeOf(one.id, trueParts.value)) draft(`values:${id}`, false);
    say(t("documents.page.assessments.dropped", { title: assessmentTitle(one) }));
  } catch (error) {
    dropping.value = null;
    const code = error instanceof ApiError ? error.code : undefined;
    const words = code === "stale_revision" ? t("documents.page.assessments.changedMeanwhile") : refusalText(code);
    dropFailure.value = words ? { text: words, failed: true } : failureNotice(error, t("documents.page.assessments.dropFailed"));
  }
  await reload();
}

// assessments gone with a reading, a form of theirs open or a draft of their levels
useGoneRows(
  () => listed.value?.assessments.map((one) => one.id) ?? null,
  () => [...(opened.value?.id ? [opened.value.id] : []), ...idsOf(drafting.value)],
  async (ids) => {
    for (const id of ids) draft(`values:${id}`, false);
    if (opened.value?.id && ids.includes(opened.value.id)) void close();
    say(t("documents.page.assessments.gone"));
    await nextTick();
    if (focusIsFree()) heading.value?.focus();
  },
);
// closed: a form without a draft goes, and does not come back with the keyboard as the document opens
watch(
  () => listed.value?.editable === false && !drafting.value.has("form"),
  (idle) => {
    if (idle) opened.value = null;
  },
);
const closingSaid = useClosingSaid(
  () => readOnly.value,
  () => drafting.value.size > 0,
  heading,
);
watch(
  () => drafting.value.size > 0,
  (open) => emit("dirty", open),
);
onBeforeUnmount(() => emit("dirty", false));
onMounted(load);
watch(() => props.refresh, () => void load());
</script>

<template>
  <section class="assessments" aria-labelledby="document-assessments">
    <!-- tabindex -1: where the keyboard goes once a form, a dialog or a retry's button went -->
    <h2 id="document-assessments" ref="heading" tabindex="-1">{{ t("documents.page.assessments.heading") }}</h2>
    <p v-if="!(reader && listed && !tops.length)" class="assessments__note">{{ t("documents.page.assessments.intro") }}</p>
    <template v-if="listed === null">
      <EmptyState v-if="hidden" :level="3" :title="t('conversionPage.hiddenTitle')" :body="t('refusals.file_hidden')" />
      <ErrorState v-else-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation"
        @retry="retry()" />
      <LoadingState v-else :label="t('documents.page.assessments.loading')" />
    </template>
    <template v-else>
      <p v-if="readOnly" class="assessments__note" data-test="assessments-read-only">{{ readOnly }}</p>
      <EmptyState v-if="!tops.length" :level="3" :title="t('documents.page.assessments.noneTitle')"
        :body="editable ? t('documents.page.assessments.noneBodyEditable') : t('documents.page.assessments.noneBody')" />
      <ul v-else class="assessments__list">
        <AssessmentItem v-for="assessment in tops" :key="assessment.id" :assessment="assessment" :read="listed" :parts="parts"
          :names="names" :kinds="kinds" :levels="levels" :form="form" :document-id="documentId" :editable="editable"
          :reviewable="reviewable" :opened="opened" :drafting="drafting" :closed-by="listed.closed" :actions="actions" />
      </ul>
      <AssessmentForm v-if="opened?.mode === 'add' && (editable || drafting.has('form'))" :document-id="documentId" :read="listed"
        @saved="(saved) => actions.saved(saved, true)" @changed="actions.changed()" @cancel="close(true)"
        @dirty="(open) => draft('form', open)" />
      <button v-else-if="editable && opened === null" type="button" class="btn secondary assessments__add" data-opener="add"
        @click="opened = { mode: 'add', id: null }">
        {{ t("documents.page.assessments.add") }}
      </button>
    </template>
    <!-- always in the page, so the first word is read out -->
    <p class="assessments__status" role="status">{{ status }}</p>
    <!-- always in the page: the document closed under a draft, as it is read -->
    <p class="visually-hidden" role="status" data-test="closing-said">{{ closingSaid }}</p>
    <!-- in the page from the start, so its first word is heard -->
    <PartialState :notice="formMissing" :retry="true" @retry="retry()" />
    <PartialState :notice="dropFailure" />
    <!-- in the page from the start, so a failure of a later reading is heard -->
    <PartialState :notice="listed !== null ? failure : null" :retry="!hidden" @retry="retry()" />
    <ConfirmDialog v-if="dropping" :title="t('documents.page.assessments.dropTitle')" :message="dropMessage"
      :confirm-label="t('documents.page.assessments.dropConfirm')" @confirm="confirmDrop" @cancel="dropping = null" />
  </section>
</template>

<style scoped>
.assessments {
  display: grid;
  gap: var(--space-3);
  align-content: start;
}

.assessments h2,
.assessments__note,
.assessments__status {
  margin: 0;
}

/* Empty, it takes no room - as a cell of the grid its gap would stand twice - but stays in the page. */
.assessments__status:empty {
  position: absolute;
}

.assessments__note {
  max-width: var(--reading-width);
  color: var(--text-muted);
}

.assessments__list {
  display: grid;
  gap: var(--space-4);
  margin: 0;
  padding: 0;
  list-style: none;
}

.assessments__add {
  justify-self: start;
}
</style>
