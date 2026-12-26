<script setup lang="ts">
/**
 * What one curriculum of a row is counted by (plan M4 A2; settlingFacets.ts): its subject, grades, school forms and
 * stages, corrected by hand and saved at once. `saved`: the row is to be read again, its proposal may be another;
 * `stale`: it is another than shown.
 */
import { computed, ref, useId, watch } from "vue";

import type { FacetsGiven, SettlingFacets } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import { messages, t } from "@/i18n/de";
import type { Notice } from "@/notice";
import { byHand, carriedOver, facetsDraftOf, facetsToSend, givenBack, saveFacets, spanOk } from "@/settlingFacets";

const props = defineProps<{ documentId: string; facet: SettlingFacets; /** Where the row has more than one. */ number: number | null }>();
const emit = defineEmits<{ saved: []; stale: [] }>();

const id = useId();
const draft = ref(facetsDraftOf(props.facet));
const busy = ref(false);
const problem = ref<Notice | null>(null);
const nothing = ref(false);

const GRADES = Array.from({ length: 14 }, (_, grade) => grade);
const { subjects, schoolForms, stages } = messages.settling;
const gradeWord = (grade: number): string => (grade === 0 ? t("settling.facets.kindergarten") : String(grade));

const own = computed(() => byHand(props.facet));
const FACTS = { ...messages.settling.facts, stages: t("settling.facets.stages") };
const ownText = computed(() => t("settling.facets.byHand", { facts: own.value.map((fact) => FACTS[fact]).join(", ") }));

// read anew, it is what the row shows; what was changed stays only where the saving failed
watch(
  () => props.facet,
  (now, before) => {
    if (now.revision !== before.revision) draft.value = problem.value ? carriedOver(draft.value, before, now) : facetsDraftOf(now);
  },
);
watch(draft, () => (nothing.value = false), { deep: true });

async function send(given: FacetsGiven): Promise<void> {
  busy.value = true;
  problem.value = null;
  const done = await saveFacets(props.documentId, props.facet, given);
  busy.value = false;
  if (done.end === "done") return emit("saved");
  problem.value = done.notice;
  if (done.end === "stopped") emit("stale");
}

function save(): void {
  if (busy.value) return;
  problem.value = null;
  if (!spanOk(draft.value)) {
    problem.value = { text: t("settling.facets.wrongSpan"), failed: true };
    return;
  }
  const given = facetsToSend(props.facet, draft.value);
  nothing.value = given === null;
  if (given) void send(given);
}

function giveBack(): void {
  if (!busy.value) void send(givenBack(props.facet));
}
</script>

<template>
  <form class="facets" novalidate :aria-labelledby="number === null ? undefined : `${id}-heading`" @submit.prevent="save">
    <h5 v-if="number !== null" :id="`${id}-heading`">{{ t("settling.facets.heading", { number }) }}</h5>
    <div class="field-grid">
      <div class="field">
        <label :for="`${id}-subject`">{{ t("settling.facets.subject") }}</label>
        <select :id="`${id}-subject`" v-model="draft.subject" class="form-select">
          <option value="">{{ t("settling.facets.noSubject") }}</option>
          <option v-for="(name, subject) in subjects" :key="subject" :value="subject">{{ name }}</option>
        </select>
      </div>
      <div class="field">
        <label :for="`${id}-from`">{{ t("settling.facets.from") }}</label>
        <select :id="`${id}-from`" v-model="draft.from" class="form-select">
          <option value="">{{ t("settling.facets.noGrades") }}</option>
          <option v-for="grade in GRADES" :key="grade" :value="String(grade)">{{ gradeWord(grade) }}</option>
        </select>
      </div>
      <div class="field">
        <label :for="`${id}-to`">{{ t("settling.facets.to") }}</label>
        <select :id="`${id}-to`" v-model="draft.to" class="form-select">
          <option value="">{{ t("settling.facets.noGrades") }}</option>
          <option v-for="grade in GRADES" :key="grade" :value="String(grade)">{{ gradeWord(grade) }}</option>
        </select>
      </div>
    </div>
    <fieldset class="facets__set">
      <legend>{{ t("settling.facets.forms") }}</legend>
      <label v-for="(name, form) in schoolForms" :key="form"><input v-model="draft.forms" type="checkbox" :value="form" /> {{ name }}</label>
    </fieldset>
    <fieldset class="facets__set">
      <legend>{{ t("settling.facets.stages") }}</legend>
      <label v-for="(name, stage) in stages" :key="stage"><input v-model="draft.stages" type="checkbox" :value="stage" /> {{ name }}</label>
    </fieldset>
    <p v-if="problem" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
    <p v-if="own.length" class="field__hint">{{ ownText }}</p>
    <div class="facets__ways">
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button type="submit" class="btn secondary" :aria-disabled="busy || undefined">{{ t("settling.facets.save") }}</button>
      <button v-if="own.length" type="button" class="btn link" :aria-disabled="busy || undefined" @click="giveBack">{{ t("settling.facets.back") }}</button>
    </div>
    <p role="status" class="facets__nothing"><template v-if="nothing">{{ t("settling.facets.nothing") }}</template></p>
  </form>
</template>

<style scoped>
.facets {
  display: grid;
  gap: var(--space-2);
}

.facets h5,
.facets p {
  margin: 0;
}

.facets h5 {
  font-size: 1rem;
}

.facets__set {
  margin: 0;
  padding: 0;
  border: 0;
  min-inline-size: 0;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(14rem, 100%), 1fr));
  gap: var(--space-0) var(--space-2);
}

.facets__set legend {
  padding: 0;
  font-weight: 600;
}

.facets__set label {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  min-height: 24px;
}

/* The box beside its name, as .regions__box has it (RegionBoxes.vue). WCAG 2.5.8: 24px at least. */
.facets__set input[type="checkbox"] {
  flex: none;
  inline-size: 1.5rem;
  block-size: 1.5rem;
  min-height: 0;
  margin: 0;
  padding: 0;
}

.facets__ways {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
}

.facets__nothing:empty {
  display: none;
}
</style>
