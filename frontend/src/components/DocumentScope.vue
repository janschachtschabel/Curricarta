<script setup lang="ts">
/**
 * What a document's specifications are and where they apply, on its page (plan M3a H1; backend
 * GET /documents/{id}/specifications): each specification with its kind, title and field, its variants (X1's, to
 * read), its own levels, time spans and workloads and its applicability contexts, each in words (scopeWords.ts) by
 * the labels of the values' form - a form that did not come leaves the last part of each IRI. The document's owner
 * and the editors set title and field while it is open (SpecificationForm), and its values and contexts as a whole
 * in the values' form (ValueSection, plan M3a join of G and H) - the editors their review status there too, the
 * holder's revision moving with it; saved or reviewed, the list is read again. A draft the document closed under
 * stays, in words, to copy; a draft open in either form the section tells the page (`dirty`, its leave
 * guard); one gone with a reading is said (goneRows.ts). Closed, or another's, the section says why it is to read only. Read as
 * sectionReading.ts reads: loading, a failure with a retry, content no longer the reader's said apart; read again
 * as the page's extraction moves on (`refresh`).
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { getForm, getSpecifications, type Form, type Specification, type Specifications } from "@/api";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import SpecificationForm from "@/components/SpecificationForm.vue";
import ValueSection from "@/components/ValueSection.vue";
import { entryAnchor } from "@/entryAnchor";
import { useClosingSaid } from "@/closedDraft";
import { focusIsFree } from "@/focusRescue";
import { idsOf, useGoneRows } from "@/goneRows";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { REVIEW_TONES, statusOf, statusWord } from "@/reviewStatus";
import { reviewWords, type ReviewOutcome } from "@/rowReview";
import { contextWords, joined, labelsOf, levelWords, spanWords, stated, workloadWords } from "@/scopeWords";
import { readIn, useSectionReading } from "@/sectionReading";
import { isEditor } from "@/session";
import { specificationRow, type Holder } from "@/valueHolder";

// `refresh`: bumped by the page as the extraction moves on, which may write the specifications (X1); `frozen`: the
// page knows the document frozen
const props = defineProps<{ documentId: string; sector: string; refresh?: number; frozen?: boolean; reader?: boolean }>();
const emit = defineEmits<{ dirty: [open: boolean] }>();

const heading = ref<HTMLElement | null>(null);
// the values' form names the concepts; without it the section still shows what the specifications say
const read = async (): Promise<[Specifications, Form | null]> =>
  Promise.all([getSpecifications(props.documentId), getForm(props.sector).catch(() => null)]);
const { shown, failure, hidden, load, retry } = useSectionReading(read, t("documents.page.scope.loadFailed"), heading);
// a specification as a save gave it back, shown until a reading of the section catches up with it
const saved = ref<Record<string, Specification>>({});

// the forms holding a draft, `values:<id>` and `title:<id>`: the form stays where the document closes under it
const drafting = ref<ReadonlySet<string>>(new Set());
const status = ref("");

const form = computed(() => shown.value?.[1] ?? null);
const labels = computed(() => labelsOf(form.value));
const scope = computed(() => readIn(shown.value?.[0] ?? null, props.frozen, hidden.value));
// each as the later of its reading and its save: any reading newer than a save - a retry's too - takes its place
const specifications = computed(() =>
  (scope.value?.specifications ?? []).map((specification) => {
    const kept = saved.value[specification.id];
    return kept && kept.revision > specification.revision ? kept : specification;
  }),
);
// to who may edit them: their values' form did not come, so they cannot be edited now - said, with a retry
const formMissing = computed(() => {
  const editable = !!scope.value?.editable && specifications.value.length > 0;
  return editable && form.value === null ? { text: t("documents.page.scope.formFailed") } : null;
});
/** Words that are not there may be withheld: which, is not told. */
const withheld = computed(() => scope.value !== null && scope.value.wording !== "full");
const readOnly = computed(() => {
  const found = scope.value;
  // hidden: the failed reading says it; who only reads is told nothing of editing
  if (!found || found.editable || hidden.value || props.reader) return null;
  return found.closed ? t(`documents.page.scope.closed.${found.closed}`) : t("documents.page.scope.readOnly");
});

function ownValues(specification: Specification): string[] {
  const values = specification.values;
  return [
    ...values.level_assignments.map((level) => stated(levelWords(level, labels.value), level.review_status)),
    ...values.time_spans.map((span) => stated(spanWords(span, labels.value), span.review_status)),
    ...values.workloads.map((workload) => stated(workloadWords(workload, labels.value), workload.review_status)),
  ];
}

/** The tone of a review status's badge; its word stands in it. */
function tone(reviewStatus: string): string {
  const status = statusOf(reviewStatus);
  return status ? REVIEW_TONES[status] : "neutral";
}

function keep(specification: Specification): void {
  saved.value = { ...saved.value, [specification.id]: specification };
}

// read again: a save the reading caught up with is let go
async function reload(): Promise<void> {
  await load();
  const read = new Map((scope.value?.specifications ?? []).map((one) => [one.id, one.revision]));
  saved.value = Object.fromEntries(Object.entries(saved.value).filter(([id, kept]) => (read.get(id) ?? Infinity) < kept.revision));
}

// a specification's set answers the specification as stored: the title's form goes on from its revision at once
function valuesSaved(answer: Holder): void {
  keep(answer as Specification);
  void reload();
}

function draft(form: string, open: boolean): void {
  const now = new Set(drafting.value);
  if (open) now.add(form);
  else now.delete(form);
  drafting.value = now;
}

// a value's or context's review, in words naming it: set or changed meanwhile, the list is read again
function reviewed(done: Exclude<ReviewOutcome, { outcome: "failed" }>, _key: string, words?: string): void {
  status.value = sayAnew(status.value, words ?? reviewWords(done));
  if (done.outcome !== "refused") void reload();
}

// a specification gone, as a save said or a reading: the keyboard, where it was at its forms, to the heading
async function gone(ids: string[], read = true): Promise<void> {
  drafting.value = new Set([...drafting.value].filter((key) => !ids.some((id) => key.endsWith(`:${id}`))));
  status.value = sayAnew(status.value, t("documents.page.scope.gone"));
  if (read) await reload();
  await nextTick();
  if (focusIsFree()) heading.value?.focus();
}
useGoneRows(
  () => scope.value?.specifications.map((one) => one.id) ?? null,
  () => idsOf(drafting.value),
  (ids) => gone(ids, false),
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
watch(() => props.refresh, reload);
</script>

<template>
  <section class="scope" aria-labelledby="document-scope">
    <!-- tabindex -1: where the keyboard goes once a retry's button went with its notice -->
    <h2 id="document-scope" ref="heading" tabindex="-1">{{ t("documents.page.scope.heading") }}</h2>
    <p v-if="!(reader && scope && !specifications.length)" class="scope__note">{{ t("documents.page.scope.intro") }}</p>
    <template v-if="scope === null">
      <EmptyState v-if="hidden" :level="3" :title="t('conversionPage.hiddenTitle')" :body="t('refusals.file_hidden')" />
      <ErrorState
        v-else-if="failure"
        :message="failure.text"
        :reason="failure.reason"
        :explanation="failure.explanation"
        @retry="retry()"
      />
      <LoadingState v-else :label="t('documents.page.scope.loading')" />
    </template>
    <EmptyState
      v-else-if="!specifications.length && scope.closed === 'frozen'"
      :level="3"
      :title="t('documents.page.scope.frozenNoneTitle')"
      :body="t('documents.page.scope.frozenNoneBody')"
    />
    <EmptyState
      v-else-if="!specifications.length"
      :level="3"
      :title="t('documents.page.scope.noneTitle')"
      :body="t('documents.page.scope.noneBody')"
    />
    <template v-else>
      <p v-if="readOnly" class="scope__note" data-test="scope-read-only">{{ readOnly }}</p>
      <article v-for="specification in specifications" :key="specification.id" class="scope__specification">
        <!-- tabindex -1: where a finding on it leads -->
        <h3 :id="entryAnchor(specification.id)" tabindex="-1"><bdi class="scope__title">{{ specification.title }}</bdi></h3>
        <dl class="facts">
          <dt>{{ t("documents.page.scope.kind") }}</dt>
          <dd>{{ t(`documents.page.scope.kinds.${specification.spec_kind}`) }}</dd>
          <dt>{{ t("documents.page.scope.field") }}</dt>
          <dd>
            <bdi>{{ specification.field_text || (withheld ? t("documents.withheld.short") : t("documents.page.scope.none")) }}</bdi>
          </dd>
          <dt>{{ t("documents.page.scope.variants") }}</dt>
          <dd>
            <bdi>{{
              joined(
                specification.variants.map((variant) => variant.label),
                t("documents.page.scope.listSeparator"),
              ) || t("documents.page.scope.none")
            }}</bdi>
          </dd>
          <dt>{{ t("documents.page.scope.values") }}</dt>
          <dd>{{ joined(ownValues(specification)) || t("documents.page.scope.noValues") }}</dd>
          <dt>{{ t("documents.page.scope.contexts") }}</dt>
          <dd>
            <ul v-if="specification.contexts.length" class="scope__contexts">
              <li v-for="context in specification.contexts" :key="context.id" data-test="scope-context">
                <!-- the badge's word, then what the context states: one space between, on one line -->
                <span class="status-badge" :class="tone(context.review_status)">{{ statusWord(context.review_status) }}</span> <bdi>{{ joined(contextWords(context, labels, withheld)) }}</bdi>
              </li>
            </ul>
            <template v-else>{{ t("documents.page.scope.noContexts") }}</template>
          </dd>
        </dl>
        <SpecificationForm
          v-if="scope.editable || drafting.has(`title:${specification.id}`)"
          :key="specification.id"
          :specification="specification"
          :read="scope"
          @saved="keep"
          @changed="reload()"
          @gone="gone([specification.id])"
          @dirty="(open) => draft(`title:${specification.id}`, open)"
        />
        <ValueSection
          v-if="form && (scope.editable || drafting.has(`values:${specification.id}`))"
          :key="`values-${specification.id}`"
          :row="specificationRow(specification)"
          :form="form"
          :document-id="documentId"
          :editable="scope.editable"
          :reviewable="scope.editable && isEditor()"
          :closed-by="scope.editable ? null : scope.closed"
          :on-saved="valuesSaved"
          :on-reviewed="reviewed"
          @closed="reload()"
          @gone="gone([specification.id])"
          @dirty="(open) => draft(`values:${specification.id}`, open)"
        />
      </article>
    </template>
    <!-- always in the page, so the first word is read out -->
    <p class="scope__status" role="status">{{ status }}</p>
    <!-- always in the page: the document closed under a draft, as it is read -->
    <p class="visually-hidden" role="status" data-test="closing-said">{{ closingSaid }}</p>
    <!-- in the page from the start, so its first word is heard -->
    <PartialState :notice="formMissing" :retry="true" @retry="retry()" />
    <!-- in the page from the start, so a failure of a later reading is heard -->
    <PartialState :notice="scope !== null ? failure : null" :retry="!hidden" @retry="retry()" />
  </section>
</template>

<style scoped>
.scope {
  display: grid;
  gap: var(--space-3);
  align-content: start;
}

.scope h2,
.scope h3,
.scope .facts,
.scope__note,
.scope__status {
  margin: 0;
}

/* Empty, it takes no room - as a cell of the grid its gap would stand twice - but stays in the page. */
.scope__status:empty {
  position: absolute;
}

.scope__note {
  max-width: var(--reading-width);
  color: var(--text-muted);
}

.scope__specification {
  display: grid;
  gap: var(--space-2);
}

.scope__title {
  overflow-wrap: anywhere;
}

.scope__contexts {
  margin: 0;
  padding-inline-start: var(--space-3);
}
</style>
