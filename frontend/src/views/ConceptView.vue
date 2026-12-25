<script setup lang="ts">
/**
 * One concept with all the account may know of it (plan M3d A1; backend GET /api/v1/concepts/{id}): its name, class and
 * how it stands, its definition and other names, what is broader, a competency's content - each a way to its own page -
 * and what it is linked to in the authority data (ConceptAlignments), by hand too where an editor reads a confirmed one
 * (ConceptAlignmentEditor). For every account; what an editor alone may see, the server leaves out. One merged into
 * another says so and leads there: its address was given on, and whoever follows it is told why another name stands
 * there. One that is not there and one the account may not read are told alike, as the server does.
 */
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { ApiError, getConcept, type Concept } from "@/api";
import ConceptAlignmentEditor from "@/components/ConceptAlignmentEditor.vue";
import ConceptAlignments from "@/components/ConceptAlignments.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import { ALIGNED } from "@/conceptAlignments";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";
import { failureNotice, type Notice } from "@/notice";
import { pageTitle } from "@/pageTitle";
import { isEditor } from "@/session";

const props = defineProps<{ id: string }>();

const concept = ref<Concept | null>(null);
const missing = ref(false);
const failure = ref<Notice | null>(null);
const heading = ref<HTMLElement | null>(null);
/** It was one to link by hand when the page opened. Merged since, its editor stays to tell what became of a choice. */
const linkable = ref(false);
// The latest question counts: an answer for a concept left meanwhile is dropped
let generation = 0;

/** The names it goes by, and those it had before; words that only tell its meaning apart are no names. */
const names = computed(() => {
  const all = concept.value?.names ?? [];
  return [
    { key: "names", label: t("conceptPage.names"), names: all.filter(({ role }) => role === "alt") },
    { key: "former", label: t("conceptPage.former"), names: all.filter(({ role }) => role === "hidden" || role === "ambiguous") },
  ].filter((group) => group.names.length);
});
/** The concepts it leads to. */
const related = computed(() => {
  const { broader = [], content = null } = concept.value ?? {};
  return [
    { key: "broader", label: t("conceptPage.broader"), concepts: broader },
    { key: "content", label: t("conceptPage.content"), concepts: content ? [content] : [] },
  ].filter((group) => group.concepts.length);
});
/** An editor could link it, were it confirmed. */
const unconfirmed = computed(
  () => isEditor() && concept.value?.state === "proposed" && ALIGNED[concept.value.concept_class].length > 0,
);

async function load(): Promise<void> {
  const mine = ++generation;
  concept.value = null;
  missing.value = false;
  failure.value = null;
  try {
    const found = await getConcept(props.id);
    if (mine !== generation) return;
    concept.value = found;
    linkable.value = found.state === "confirmed" && ALIGNED[found.concept_class].length > 0;
  } catch (error) {
    if (mine !== generation) return;
    // an id that is no UUID (422) is no concept's: trying again could not help either
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) missing.value = true;
    else failure.value = failureNotice(error, t("conceptPage.loadFailed"));
  }
}

/** The button pressed goes with the failure: the keyboard to the heading, unless it is elsewhere by then. */
async function retry(): Promise<void> {
  await load();
  await nextTick();
  if (focusIsFree()) heading.value?.focus();
}

onMounted(load);
watch(() => props.id, load);
// The tab names the concept once it is known; until then the router's name for the page stands
watch(concept, (found) => {
  if (found) document.title = pageTitle(conceptName(found));
});
</script>

<template>
  <div class="page concept">
    <!-- tabindex -1: where the keyboard goes once a retry's button went -->
    <h1 ref="heading" tabindex="-1">
      <bdi v-if="concept" :lang="foreign(concept)">{{ conceptName(concept) }}</bdi>
      <template v-else>{{ t("app.titles.concept") }}</template>
    </h1>
    <EmptyState v-if="missing" :level="2" :title="t('conceptPage.missingTitle')" :body="t('conceptPage.missingBody')" />
    <ErrorState v-else-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="retry" />
    <LoadingState v-else-if="!concept" :label="t('conceptPage.loading')" />
    <template v-else>
      <p class="concept__kind" data-test="concept-facts">
        {{
          t("conceptReview.existing.facts", {
            kind: t(`interpretation.concepts.classes.${concept.concept_class}`),
            state: t(`conceptReview.existing.states.${concept.state}`),
          })
        }}
      </p>
      <p v-if="concept.merged_into" class="page-notice" data-test="concept-merged">
        {{ t("conceptPage.merged") }}
        <RouterLink class="section-link" :to="{ name: 'concept', params: { id: concept.merged_into.id } }">
          <bdi :lang="foreign(concept.merged_into)">{{ conceptName(concept.merged_into) }}</bdi>
        </RouterLink>
      </p>
      <p v-if="concept.document_id" data-test="concept-document">
        {{ t("conceptPage.proposal") }}
        <RouterLink class="section-link" :to="{ name: 'document', params: { id: concept.document_id } }">{{ t("conceptPage.toDocument") }}</RouterLink>
      </p>
      <p v-if="concept.definition" class="concept__definition"><bdi>{{ concept.definition }}</bdi></p>
      <dl v-if="names.length || related.length" class="facts">
        <div v-for="group in names" :key="group.key" :data-test="`concept-${group.key}`">
          <dt>{{ group.label }}</dt>
          <dd>
            <ul class="concept__list">
              <li v-for="name in group.names" :key="`${name.role} ${name.language} ${name.label}`">
                <bdi :lang="foreign(name)">{{ name.label }}</bdi>
              </li>
            </ul>
          </dd>
        </div>
        <div v-for="group in related" :key="group.key" :data-test="`concept-${group.key}`">
          <dt>{{ group.label }}</dt>
          <dd>
            <ul class="concept__list">
              <li v-for="one in group.concepts" :key="one.id">
                <RouterLink class="section-link" :to="{ name: 'concept', params: { id: one.id } }">
                  <bdi :lang="foreign(one)">{{ conceptName(one) }}</bdi>
                </RouterLink>
              </li>
            </ul>
          </dd>
        </div>
      </dl>
      <ConceptAlignmentEditor v-if="linkable && isEditor()" :concept="concept" @read="concept = $event" />
      <template v-else>
        <ConceptAlignments :alignments="concept.alignments" :introductions="concept.introductions" :labels="concept.labels" />
        <p v-if="unconfirmed" data-test="concept-unconfirmed">
          {{ t("conceptPage.confirmFirst") }}
          <RouterLink class="section-link" :to="{ name: 'concepts' }">{{ t("conceptPage.toReview") }}</RouterLink>
        </p>
      </template>
    </template>
  </div>
</template>

<style scoped>
.concept {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  overflow-wrap: anywhere;
}

.concept h1,
.concept p {
  margin: 0;
}

.concept__kind {
  color: var(--text-muted);
}

.concept__definition {
  max-inline-size: var(--reading-width);
}

.concept__list {
  margin: 0;
  padding: 0;
  list-style: none;
}
</style>
