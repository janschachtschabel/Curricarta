<script setup lang="ts">
/**
 * What each curriculum of a school's document is counted by on the map (plan M4 A4): its subject, grades and school
 * form, and for the editors the way to correct them - also of a frozen or published one, whose content stays.
 */
import { nextTick, onMounted, ref, watch } from "vue";

import { getDocumentFacets, type DocumentFacets } from "@/api";
import DocumentFacetsForm from "@/components/DocumentFacetsForm.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import { gradesText } from "@/documentFacets";
import { messages, t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { word } from "@/registerWords";
import { isEditor } from "@/session";

const props = defineProps<{ documentId: string; /** Read again as this changes. */ refresh: number }>();

const curricula = ref<DocumentFacets[] | null>(null);
const failure = ref<Notice | null>(null);
const open = ref<string | null>(null);
const said = ref("");
const root = ref<HTMLElement | null>(null);
let generation = 0;

async function load(): Promise<void> {
  const mine = ++generation;
  try {
    const found = await getDocumentFacets(props.documentId);
    if (mine !== generation) return;
    curricula.value = found;
    failure.value = null;
  } catch (error) {
    if (mine === generation) failure.value = failureNotice(error, t("documents.page.counted.loadFailed"));
  }
}
onMounted(() => void load());
watch(
  () => props.refresh,
  () => void load(),
);

const subjectWord = (subject: string | null) => (subject ? word(messages.holdings.subjects, subject) : t("documents.page.counted.unknown"));
const formWords = (forms: string[]) => forms.map((form) => word(messages.holdings.schoolForms, form)).join(", ") || t("documents.page.counted.unknown");
const FACTS = {
  subject: t("documents.page.counted.subject"),
  grades: t("documents.page.counted.gradesHeading"),
  school_forms: t("documents.page.counted.schoolForm"),
};
const contradiction = ({ disagrees }: DocumentFacets) =>
  t("documents.page.counted.disagrees", { facts: disagrees.map((fact) => FACTS[fact]).join(", ") });

/** The form closed, the keyboard goes back to the button that opened it. */
async function close(): Promise<void> {
  const was = open.value;
  open.value = null;
  await nextTick();
  root.value?.querySelector<HTMLElement>(`[data-change="${was}"]`)?.focus();
}

function saved(facets: DocumentFacets): void {
  generation++; // a reading on its way is older than this
  curricula.value = curricula.value?.map((one) => (one.specification_id === facets.specification_id ? facets : one)) ?? null;
  said.value = sayAnew(said.value, t("documents.page.counted.saved"));
  void close();
}
</script>

<template>
  <section ref="root" aria-labelledby="document-counted">
    <h2 id="document-counted" tabindex="-1">{{ t("documents.page.counted.heading") }}</h2>
    <ErrorState v-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="load" />
    <LoadingState v-else-if="!curricula" />
    <p v-else-if="!curricula.length">{{ t("documents.page.counted.none") }}</p>
    <div v-for="(one, index) in curricula ?? []" :key="one.specification_id" class="counted">
      <h3 v-if="curricula!.length > 1">{{ t("documents.page.counted.curriculum", { number: index + 1 }) }}</h3>
      <dl class="facts">
        <dt>{{ FACTS.subject }}</dt>
        <dd>{{ subjectWord(one.subject) }}</dd>
        <dt>{{ FACTS.grades }}</dt>
        <dd>{{ gradesText(one.grades) }}</dd>
        <dt>{{ FACTS.school_forms }}</dt>
        <dd>{{ formWords(one.school_forms) }}</dd>
      </dl>
      <p v-if="one.disagrees.length">{{ contradiction(one) }}</p>
      <template v-if="isEditor()">
        <DocumentFacetsForm
          v-if="open === one.specification_id"
          :document-id="documentId"
          :facets="one"
          @saved="saved"
          @stale="load"
          @cancel="close"
        />
        <button v-else type="button" class="btn secondary btn-sm" :data-change="one.specification_id" @click="open = one.specification_id">
          {{ t("documents.page.counted.change") }}
          <span v-if="curricula!.length > 1" class="visually-hidden">{{ t("documents.page.counted.curriculum", { number: index + 1 }) }}</span>
        </button>
      </template>
    </div>
    <!-- always in the page, so its first word is read out -->
    <p class="visually-hidden" role="status">{{ said }}</p>
  </section>
</template>

<style scoped>
.counted + .counted {
  margin-block-start: var(--space-3);
}
</style>
