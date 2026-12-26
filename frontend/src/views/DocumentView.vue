<script setup lang="ts">
/**
 * One document made of an entry's conversion (plan M1 7.5, 7a, 8b): what it is for, its extraction
 * (DocumentExtraction: followed, cancelled, started again), its work packages (DocumentUnits), what the stages
 * found on it with the repair offered to its owner (DocumentFindings) and the runs of its stages (DocumentRuns).
 * The page reads the document again when its extraction has moved on or a repair was started, its work packages
 * and findings at each progress too, and how its interpretation stands (DocumentInterpretation, plan M3b H1).
 * One of vocational education says what occupation it trains for (DocumentOccupation, plan M3c F2), read again too
 * as a step of the interpretation, which proposes it, has ended.
 * No repair is offered while a job of the document waits or runs: one followed under the extraction, or one just
 * started and not yet read with the document. Which revision it is stands at
 * the top (RevisionNotice: frozen, with the draft copy for an editor; or a draft copy) for who works on it; where it
 * comes from (DocumentSource) beside its facts, the sections that edit it below (DocumentEditors: its applicability,
 * rules and assessments, a draft there asked about before the page goes). What is about the curriculum stands first:
 * its work, IRI and revision (DocumentEdition) below, and an editor freezes it there (DocumentFreeze, plan M1 9.10).
 * A document newly frozen - by the freeze, or a reading that finds it so under a form - is said: the keyboard, where
 * nothing holds it, goes to the notice, which names itself; held elsewhere, it stays and a region says it.
 *
 * Its publication is given and taken back below (DocumentPublication, plan M4v A5). An account that only reads it is
 * shown what is told it (documentReading.ts), and nothing else is asked for: the document comes first, for it says so.
 */
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { ApiError, getDocument, getRuns, type CurriculumDocument, type Run } from "@/api";
import DocumentAbsent from "@/components/DocumentAbsent.vue";
import DocumentEdition from "@/components/DocumentEdition.vue";
import DocumentEditors from "@/components/DocumentEditors.vue";
import DocumentExport from "@/components/DocumentExport.vue";
import DocumentExtraction from "@/components/DocumentExtraction.vue";
import DocumentFacets from "@/components/DocumentFacets.vue";
import DocumentFacts from "@/components/DocumentFacts.vue";
import DocumentFindings from "@/components/DocumentFindings.vue";
import DocumentFreeze from "@/components/DocumentFreeze.vue";
import DocumentInterpretation from "@/components/DocumentInterpretation.vue";
import DocumentKernExport from "@/components/DocumentKernExport.vue";
import DocumentPublication from "@/components/DocumentPublication.vue";
import DocumentRuns from "@/components/DocumentRuns.vue";
import DocumentSource from "@/components/DocumentSource.vue";
import DocumentOccupation from "@/components/DocumentOccupation.vue";
import DocumentOutdated from "@/components/DocumentOutdated.vue";
import DocumentMemOrigin from "@/components/DocumentMemOrigin.vue";
import DocumentUnits from "@/components/DocumentUnits.vue";
import DocumentWays from "@/components/DocumentWays.vue";
import EmptyState from "@/components/EmptyState.vue";
import PartialState from "@/components/PartialState.vue";
import RevisionNotice from "@/components/RevisionNotice.vue";
import WithheldNote from "@/components/WithheldNote.vue";
import { curriculaBack } from "@/curriculaPlace";
import { toldOf } from "@/documentReading";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { pageTitle } from "@/pageTitle";

const props = defineProps<{ id: string }>();
const curricula = curriculaBack(useRouter());

const document_ = ref<CurriculumDocument | null>(null);
const runs = ref<Run[]>([]);
const loading = ref(true);
const missing = ref(false);
const failure = ref<Notice | null>(null);
// The latest question counts: an answer for a document left meanwhile is dropped
let generation = 0;
// the editor sections that hold a draft, by their headings: freezing asks about them first
const drafts = ref<string[]>([]);
// The start form led here to an extraction that ran already for the file (ExtractionStart.vue)
const led = ref(false);
// A frozen document's notice led here to the draft copy it made (RevisionNotice.vue)
const copied = ref(false);
const notice = ref<InstanceType<typeof RevisionNotice> | null>(null);
// what the page says of the document as a whole: that it was frozen, where the keyboard was elsewhere
const said = ref("");
// bumped as the extraction moves on: the work packages and the findings are read again
const unitsRead = ref(0);
// bumped as a step of the interpretation ended
const interpreted = ref(0);
// bumped as the publication found the entry's rights changed
const rightsRead = ref(0);
// a job of the document waits or runs, as DocumentExtraction follows it
const jobOpen = ref(false);
// a repair was started, the document not read again since
const repairStarted = ref(false);
// the document's entry, which the account does not see (DocumentSource): no way offered to its page
const sourceHidden = ref(false);

/** Whether the page that led here said `key`, said once: read again later, or come back to, the page no longer says so. */
function ledHere(key: "ledToRunning" | "copied"): boolean {
  const state: unknown = window.history.state;
  if (typeof state !== "object" || state === null || (state as Record<string, unknown>)[key] !== true) {
    return false;
  }
  window.history.replaceState({ ...state, [key]: undefined }, "");
  return true;
}

const heading = computed(() => (document_.value ? document_.value.title || t("documents.untitled") : ""));
const told = computed(() => (document_.value ? toldOf(document_.value) : null));

async function load(): Promise<void> {
  const mine = ++generation;
  loading.value = true;
  failure.value = null;
  missing.value = false;
  try {
    const found = await getDocument(props.id);
    if (mine !== generation) return;
    const ran = toldOf(found).runs ? await getRuns(props.id) : [];
    if (mine !== generation) return;
    document_.value = found;
    runs.value = ran;
    repairStarted.value = false; // the document names its job now
  } catch (error) {
    if (mine !== generation) return;
    // another's document is the 404 of one that does not exist; an id that is no UUID (422) none at all
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) {
      document_.value = null;
      missing.value = true;
    } else {
      // a document shown stays, with its forms and the job followed: the failure is said beside it
      failure.value = failureNotice(error, t("documents.page.loadFailed"));
    }
  } finally {
    if (mine === generation) loading.value = false;
  }
}

function moved(): void {
  unitsRead.value++;
  void load();
}

function repairing(): void {
  repairStarted.value = true;
  moved();
}

// Frozen, published or taken back: the page shows it so at once and reads the rest again
function stands(document: CurriculumDocument): void {
  document_.value = document;
  void load();
}

// The same document newly frozen: what went with it took the keyboard along, or the user is elsewhere
watch(
  () => [document_.value?.id, document_.value?.frozen_at ?? null] as const,
  async ([id, at], [wasId, wasAt]) => {
    if (!at || wasAt || id !== wasId) return;
    await nextTick();
    if (focusIsFree()) notice.value?.focus();
    else said.value = sayAnew(said.value, t("documents.page.revision.frozenSaid"));
  },
);

onMounted(() => {
  led.value = ledHere("ledToRunning");
  copied.value = ledHere("copied");
  void load();
});
// The tab names the document once it is known; until then the router's name for the page stands
watch(heading, (name) => {
  if (name) document.title = pageTitle(name);
});
// another entry - another document's, read anew by its own DocumentSource - is asked about anew
watch(
  () => document_.value?.source_id,
  () => (sourceHidden.value = false),
);
watch(
  () => props.id,
  () => {
    document_.value = null;
    led.value = ledHere("ledToRunning");
    copied.value = ledHere("copied");
    void load();
  },
);
</script>

<template>
  <div class="page document">
    <p v-if="document_" class="document__back">
      <RouterLink v-if="!document_.may_edit" class="back-link" data-test="document-back" :to="curricula">
        {{ t("documents.page.backToCurricula") }}
      </RouterLink>
      <RouterLink v-else-if="sourceHidden" class="back-link" data-test="document-back" :to="{ name: 'sources' }">
        {{ t("documents.page.backToRegister") }}
      </RouterLink>
      <RouterLink v-else class="back-link" data-test="document-back" :to="{ name: 'source', params: { id: document_.source_id } }">
        {{ t("documents.page.back") }}
      </RouterLink>
    </p>
    <h1 v-if="document_"><bdi class="document__title">{{ heading }}</bdi></h1>
    <h1 v-else>{{ t("app.titles.document") }}</h1>
    <DocumentOutdated v-if="document_" :document="document_" />
    <!-- the main next step and a way to each of the page's sections, ahead of them -->
    <DocumentWays v-if="document_ && !missing" :document="document_" />

    <DocumentAbsent v-if="!document_" :loading="loading" :missing="missing" :failure="failure" @retry="load()" />
    <template v-else-if="told">
      <PartialState :notice="failure" retry @retry="load()" />
      <RevisionNotice v-if="told.working || document_.own" ref="notice" :key="document_.id" :document="document_" :copied="copied" @changed="load()" />
      <WithheldNote v-if="told.content" class="document__withheld" :document="document_" />
      <!-- its entry closed to its owner: no retry changes whose content it is -->
      <EmptyState v-else :level="2" :title="t('conversionPage.hiddenTitle')" :body="t('refusals.file_hidden')" />
      <DocumentFacts class="document__section" :document="document_" :source-hidden="sourceHidden" />
      <!-- the map counts schools by them; read again as the extraction moves on -->
      <DocumentFacets v-if="told.content && document_.sector === 'school'" :key="document_.id" class="document__section"
        :document-id="document_.id" :refresh="unitsRead + interpreted" />
      <DocumentSource
        :key="document_.source_id"
        class="document__section"
        :document="document_"
        :refresh="rightsRead"
        @hidden="sourceHidden = true"
      />
      <!-- an import: the plan it was made of, its attribution and licence -->
      <DocumentMemOrigin v-if="document_.mem" class="document__section" :origin="document_.mem" />
      <DocumentEditors v-if="told.content" :key="document_.id" :document-id="document_.id" :sector="document_.sector" :refresh="unitsRead"
        :frozen="document_.frozen_at !== null" :reader="!document_.may_edit" @drafts="drafts = $event" />
      <!-- keyed: what a start of the document before gave back late stays with that one -->
      <DocumentExtraction
        v-if="told.working"
        :key="document_.id"
        class="document__section"
        :document="document_"
        :led="led"
        :imported="runs.some((run) => run.stage === 'IM' && run.state === 'done')"
        @changed="moved()"
        @progressed="unitsRead++"
        @busy="jobOpen = $event"
      />
      <!-- an import has no work packages: no extraction splits it -->
      <DocumentUnits
        v-if="told.working && !document_.mem"
        :key="document_.id"
        class="document__section"
        :document-id="document_.id"
        :refresh="unitsRead"
        :frozen="document_.frozen_at !== null"
      />
      <DocumentFindings
        v-if="told.working"
        :key="document_.id"
        class="document__section"
        :document-id="document_.id"
        :own="document_.own"
        :busy="jobOpen || repairStarted"
        :refresh="unitsRead"
        :closed="document_.frozen_at !== null"
        @started="repairing()"
      />
      <DocumentInterpretation v-if="told.working" :key="document_.id" class="document__section" :document="document_" :refresh="unitsRead"
        @ended="interpreted++" />
      <DocumentOccupation v-if="told.content && document_.sector === 'vocational'" :key="document_.id" class="document__section"
        :document-id="document_.id" :refresh="unitsRead + interpreted" :frozen="document_.frozen_at !== null" />
      <DocumentEdition :key="document_.id" class="document__section" :document="document_" @changed="load()" />
      <DocumentFreeze v-if="told.working" :key="document_.id" class="document__section" :document="document_" :drafts="drafts"
        @frozen="stands" @changed="load()" />
      <DocumentPublication :key="document_.id" class="document__section" :document="document_" @changed="stands" @rights="rightsRead++" />
      <DocumentKernExport v-if="told.graph" :key="document_.id" class="document__section" :document="document_" @changed="load()" />
      <DocumentExport
        v-if="told.memExport"
        :key="document_.id"
        class="document__section"
        :document="document_"
        @changed="load()"
      />
      <DocumentRuns v-if="told.runs" class="document__section" :runs="runs" />
    </template>
    <!-- always in the page, so a screen reader hears what it says of the document -->
    <p class="visually-hidden" role="status" data-test="document-status">{{ said }}</p>
  </div>
</template>

<style scoped>
.document__title {
  overflow-wrap: anywhere;
}

.document__withheld {
  margin-block-start: var(--space-3);
}

.document__section {
  margin-block-start: var(--space-4);
}

.document__back {
  margin: 0 0 var(--space-2);
}
</style>
