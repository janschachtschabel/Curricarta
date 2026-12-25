<script setup lang="ts">
/**
 * One register entry with all the register knows of it: what it is, where it
 * comes from and on what terms it may be used - its licence and the evidence
 * where the register has them, for an editor the form that sets them (SourceRights) -
 * and how its file came, each time it came; for editors the fetch of a candidate's
 * file (CandidateFetch) and the taking off of a wrong one (FileRemoval); for a seed's
 * candidate what is said and found of it (SourceCandidate). Where it has a file, its conversion into blocks
 * (ConversionPanel), where an extraction starts, and the documents made of it (SourceDocuments).
 */
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter, type RouteLocationRaw } from "vue-router";

import { ApiError, getSource, type SourceDetail } from "@/api";
import AcquisitionList from "@/components/AcquisitionList.vue";
import CandidateFetch from "@/components/CandidateFetch.vue";
import ConversionPanel from "@/components/ConversionPanel.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import FileRemoval from "@/components/FileRemoval.vue";
import LoadingState from "@/components/LoadingState.vue";
import MemImportPanel from "@/components/MemImportPanel.vue";
import SourceCandidate from "@/components/SourceCandidate.vue";
import SourceDocuments from "@/components/SourceDocuments.vue";
import SourceRights from "@/components/SourceRights.vue";
import { focusById, focusIsFree } from "@/focusRescue";
import { messages, t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";
import { pageTitle } from "@/pageTitle";
import { isWebAddress } from "@/readableAddress";
import { entryName, word } from "@/registerWords";
import { isEditor } from "@/session";

const props = defineProps<{ id: string }>();

const RIGHTS = "#source-rights";
const route = useRoute();
const router = useRouter();
/** The register as the reader left it - filtered - where they came from it; else the register itself. */
const registerBack = ((): RouteLocationRaw => {
  const back = router.options.history.state.back;
  const left = typeof back === "string" ? router.resolve(back) : null;
  return left?.name === "sources" ? left.fullPath : { name: "sources" };
})();

const source = ref<SourceDetail | null>(null);
// the entry's finished conversion, as its panel tells it: what a MEM plan is imported into; undefined
// until the panel knows, so that no hint is shown that is not so
const converted = ref<string | null | undefined>(undefined);
// the redaktion and the admins import (backend app/api/mem.py); the server refuses everyone else
const importer = computed(isEditor);
// whether the server told how the fetch of the entry's file stands (an editor's candidate): the section stays once
// the file has come, to say so
const fetching = ref(false);
// whether the server let the reader take the file off (an editor, of an entry of no account): what says that it is
// done stays once the file has gone
const removing = ref(false);
// how often it was: the fetch's section begins anew then, and says no more that the file had come
const removals = ref(0);
const loading = ref(true);
const missing = ref(false);
const failure = ref<Notice | null>(null);
// The latest question counts: an answer for an entry left meanwhile is dropped
let generation = 0;

async function load(): Promise<void> {
  const mine = ++generation;
  loading.value = true;
  failure.value = null;
  missing.value = false;
  try {
    const found = await getSource(props.id);
    if (mine === generation) source.value = found;
  } catch (error) {
    if (mine !== generation) return;
    source.value = null;
    // another account's upload is the 404 of an entry that does not exist; an id that is no
    // UUID (422) is no entry's at all - trying again could not help either
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) missing.value = true;
    else failure.value = failureNotice(error, t("entryPage.loadFailed"));
  } finally {
    if (mine === generation) loading.value = false;
  }
}

onMounted(load);
// The tab names the entry once it is known; until then the router's name for the page stands.
// A watcher stops with the page: an answer that comes after the reader left renames nothing.
watch(source, (found) => {
  if (found) document.title = pageTitle(entryName(found));
  if (found?.fetch) fetching.value = true;
  if (found?.file_removable) removing.value = true;
});

/** The file was taken off: its button went with it, and the keyboard goes to the fetch, where there is one. */
async function fileRemoved(found: SourceDetail): Promise<void> {
  source.value = found;
  converted.value = undefined;
  removals.value += 1;
  await nextTick(); // the sections of the entry as it is now, and `fetching`
  if (focusIsFree()) focusById(fetching.value ? "source-fetch" : "source-facts");
}
// the way of a document's page to the rights status: there only once the entry is
watch(source, async (_found, before) => {
  if (before || route.hash !== RIGHTS) return;
  await nextTick();
  focusById(RIGHTS.slice(1));
});
// another entry: the one before is not shown under its address while it loads
watch(
  () => props.id,
  () => {
    source.value = null;
    converted.value = undefined;
    fetching.value = false;
    removing.value = false;
    void load();
  },
);
</script>

<template>
  <div class="page source">
    <p class="source__back">
      <RouterLink class="back-link" :to="registerBack">{{ t("entryPage.back") }}</RouterLink>
    </p>
    <h1 v-if="source"><bdi class="source__title">{{ entryName(source) }}</bdi></h1>
    <h1 v-else>{{ t("entryPage.heading") }}</h1>

    <LoadingState v-if="loading && !source" />
    <EmptyState v-else-if="missing" :level="2" :title="t('entryPage.notFoundTitle')" :body="t('entryPage.notFoundBody')" />
    <ErrorState
      v-else-if="failure"
      :message="failure.text"
      :reason="failure.reason"
      :explanation="failure.explanation"
      @retry="load()"
    />
    <template v-else-if="source">
      <section class="source__section" aria-labelledby="source-facts">
        <!-- tabindex -1: where the keyboard goes once the file's button went, where no fetch is offered -->
        <h2 id="source-facts" tabindex="-1">{{ t("entryPage.facts.heading") }}</h2>
        <dl class="facts">
          <dt>{{ t("entryPage.facts.provenance") }}</dt>
          <dd>{{ word(messages.sources.provenance, source.provenance) }}</dd>
          <dt>{{ t("entryPage.facts.status") }}</dt>
          <dd>{{ word(messages.sources.status, source.register_status) }}</dd>
          <dt>{{ t("entryPage.facts.rights") }}</dt>
          <dd>{{ word(messages.sources.rights, source.rights_status) }}</dd>
          <template v-if="source.license">
            <dt>{{ t("entryPage.facts.license") }}</dt>
            <dd><bdi>{{ source.license }}</bdi></dd>
          </template>
          <template v-if="source.rights_evidence">
            <dt>{{ t("entryPage.facts.rightsEvidence") }}</dt>
            <dd><bdi>{{ source.rights_evidence }}</bdi></dd>
          </template>
          <template v-if="source.source_type">
            <dt>{{ t("entryPage.facts.sourceType") }}</dt>
            <dd>{{ word(messages.entryPage.sourceType, source.source_type) }}</dd>
          </template>
          <template v-if="source.country">
            <dt>{{ t("entryPage.facts.country") }}</dt>
            <dd>{{ word(messages.sources.countries, source.country) }}</dd>
          </template>
          <template v-if="source.url">
            <dt>{{ t("entryPage.facts.address") }}</dt>
            <dd>
              <!-- noreferrer: the app's own address goes to no foreign server -->
              <a v-if="isWebAddress(source.url)" class="facts__address" :href="source.url" rel="noreferrer">
                <bdi>{{ source.url }}</bdi>
              </a>
              <bdi v-else class="facts__address">{{ source.url }}</bdi>
            </dd>
          </template>
          <dt>{{ t("entryPage.facts.file") }}</dt>
          <dd>
            <bdi v-if="source.file">{{ source.file.name }}</bdi>
            <template v-else>{{ t("sources.register.noFile") }}</template>
            <FileRemoval
              v-if="removing"
              :key="source.id"
              :source-id="source.id"
              :name="source.file_removable && source.file ? source.file.name : null"
              @removed="fileRemoved"
              @unreadable="load()"
            />
          </dd>
        </dl>
        <!-- what happens to a candidate, and who does it, for a reader who cannot have it fetched -->
        <p v-if="source.seed && !source.file && !fetching" class="source__lead" data-test="candidate-next">
          {{ t("entryPage.candidateNext") }}
        </p>
      </section>

      <CandidateFetch
        v-if="fetching"
        :key="`${source.id} ${removals}`"
        class="source__section"
        :source-id="source.id"
        :fetch="source.fetch ?? null"
        @read="source = $event"
        @unreadable="load()"
      />

      <!-- the terms of use are the editors' alone (backend app/api/source_register.py) -->
      <SourceRights v-if="isEditor()" :key="source.id" class="source__section" :source="source" @changed="source = $event" />

      <section v-if="source.acquisitions.length" class="source__section" aria-labelledby="source-acquisitions">
        <h2 id="source-acquisitions">{{ t("entryPage.acquisitions.heading") }}</h2>
        <AcquisitionList :acquisitions="source.acquisitions" />
      </section>

      <ConversionPanel
        v-if="source.file"
        class="source__section"
        :source-id="source.id"
        :readable="source.conversion_readable"
        :convertible="source.conversion_engines.length > 0"
        :country="source.country"
        @converted="converted = $event"
      />
      <!-- documents are made of a conversion, of a file an engine reads -->
      <SourceDocuments
        v-if="source.file && source.conversion_readable"
        class="source__section"
        :source-id="source.id"
      />
      <MemImportPanel
        v-if="source.file && source.conversion_readable && importer && converted !== undefined"
        :key="converted ?? 'none'"
        class="source__section"
        :source-id="source.id"
        :conversion-id="converted"
        :country="source.country"
      />

      <SourceCandidate v-if="source.seed || source.check" :source="source" />
    </template>
  </div>
</template>

<style scoped>
.source__back {
  margin: 0 0 var(--space-2);
}

/* A long title breaks rather than pushing the page sideways at 320px; among the facts (style.css) an address
   does so too. */
.source__title {
  overflow-wrap: anywhere;
}

.source__section {
  margin-block-end: var(--space-4);
}

.source__lead {
  max-width: var(--reading-width);
  color: var(--text-muted);
  margin: 0 0 var(--space-2);
}
</style>
