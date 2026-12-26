<script setup lang="ts">
/**
 * The form of what a curriculum is counted by (plan M4 A2, A4; documentFacets.ts), the editors' alone: at the document,
 * in the place of the button that opened it (`cancelable`), and in a row of their list, beside those of the row's other
 * curricula. Saved at once. `stale`: it is not saved, and is to be read again; what was changed here stays.
 */
import { computed, onMounted, ref, useId, watch } from "vue";

import type { DocumentFacets, DocumentFacetsGiven } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import { byHand, carriedOver, changesOf, draftOf, givenBack, saveFacets, spanOk } from "@/documentFacets";
import { messages, t } from "@/i18n/de";
import type { Notice } from "@/notice";

const { number = null, cancelable = false, ...props } = defineProps<{
  documentId: string;
  facets: DocumentFacets;
  /** Its number among several shown together. */
  number?: number | null;
  cancelable?: boolean;
}>();
const emit = defineEmits<{ saved: [facets: DocumentFacets]; stale: []; cancel: [] }>();

const id = useId();
const draft = ref(draftOf(props.facets));
const busy = ref(false);
const problem = ref<Notice | null>(null);
const first = ref<HTMLSelectElement | null>(null);
onMounted(() => cancelable && first.value?.focus());
const nothing = ref(false);
watch(draft, () => (nothing.value = false), { deep: true });

watch(
  () => props.facets,
  (now, before) => (draft.value = carriedOver(draft.value, before, now)),
);

const GRADES = Array.from({ length: 14 }, (_, grade) => grade);
const gradeWord = (grade: number): string => (grade === 0 ? t("facets.beforeSchool") : String(grade));

const own = computed(() => byHand(props.facets));
const ownText = computed(() => t("facets.byHand", { facts: own.value.map((fact) => messages.facets.facts[fact]).join(", ") }));

async function send(given: DocumentFacetsGiven): Promise<void> {
  busy.value = true;
  problem.value = null;
  const done = await saveFacets(props.documentId, props.facets, given);
  busy.value = false;
  if (!("end" in done)) return emit("saved", done);
  problem.value = done.notice;
  if (done.end === "stopped") emit("stale");
}

function save(): void {
  if (busy.value) return;
  problem.value = null;
  if (!spanOk(draft.value)) {
    problem.value = { text: t("facets.wrongSpan"), failed: true };
    return;
  }
  const given = changesOf(props.facets, draft.value);
  nothing.value = given === null;
  if (given) void send(given);
}

function giveBack(): void {
  if (!busy.value) void send(givenBack(props.facets));
}
</script>

<template>
  <form class="counted-form" novalidate :aria-label="number === null ? t('facets.formLabel') : undefined" :aria-labelledby="number === null ? undefined : `${id}-heading`" @submit.prevent="save">
    <h5 v-if="number !== null" :id="`${id}-heading`">{{ t("facets.curriculum", { number }) }}</h5>
    <p v-if="cancelable" class="field__hint">{{ t("facets.hint") }}</p>
    <div class="field-grid">
      <div class="field">
        <label :for="`${id}-subject`">{{ t("facets.facts.subject") }}</label>
        <select :id="`${id}-subject`" ref="first" v-model="draft.subject" class="form-select">
          <option value="">{{ t("facets.unknown") }}</option>
          <option v-for="(name, subject) in messages.facets.subjects" :key="subject" :value="subject">{{ name }}</option>
        </select>
      </div>
      <div class="field">
        <label :for="`${id}-from`">{{ t("facets.from") }}</label>
        <select :id="`${id}-from`" v-model="draft.from" class="form-select">
          <option value="">{{ t("facets.unknown") }}</option>
          <option v-for="grade in GRADES" :key="grade" :value="String(grade)">{{ gradeWord(grade) }}</option>
        </select>
      </div>
      <div class="field">
        <label :for="`${id}-to`">{{ t("facets.to") }}</label>
        <select :id="`${id}-to`" v-model="draft.to" class="form-select">
          <option value="">{{ t("facets.unknown") }}</option>
          <option v-for="grade in GRADES" :key="grade" :value="String(grade)">{{ gradeWord(grade) }}</option>
        </select>
      </div>
    </div>
    <fieldset class="counted-form__set">
      <legend>{{ t("facets.facts.school_forms") }}</legend>
      <label v-for="(name, form) in messages.facets.schoolForms" :key="form"><input v-model="draft.forms" type="checkbox" :value="form" /> {{ name }}</label>
    </fieldset>
    <fieldset class="counted-form__set">
      <legend>{{ t("facets.facts.stages") }}</legend>
      <label v-for="(name, stage) in messages.facets.stages" :key="stage"><input v-model="draft.stages" type="checkbox" :value="stage" /> {{ name }}</label>
    </fieldset>
    <p v-if="problem" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
    <p v-if="own.length" class="field__hint">{{ ownText }}</p>
    <div class="counted-form__ways">
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button type="submit" class="btn" :class="cancelable ? 'primary' : 'secondary'" :aria-disabled="busy || undefined">{{ t("facets.save") }}</button>
      <button v-if="cancelable" type="button" class="btn secondary" @click="emit('cancel')">{{ t("facets.cancel") }}</button>
      <button v-if="own.length" type="button" class="btn link" :aria-disabled="busy || undefined" @click="giveBack">
        {{ t("facets.giveBack") }}
      </button>
    </div>
    <p role="status" class="counted-form__nothing"><template v-if="nothing">{{ t("facets.nothing") }}</template></p>
  </form>
</template>

<style scoped>
.counted-form {
  display: grid;
  gap: var(--space-2);
  inline-size: 100%;
  max-width: var(--reading-width);
}

.counted-form h5,
.counted-form p {
  margin: 0;
}

.counted-form h5 {
  font-size: 1rem;
}

.counted-form__nothing:empty {
  display: none;
}

.counted-form__set {
  margin: 0;
  padding: 0;
  border: 0;
  min-inline-size: 0;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(14rem, 100%), 1fr));
  gap: var(--space-0) var(--space-2);
}

.counted-form__set legend {
  padding: 0;
  font-weight: 600;
}

.counted-form__set label {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  min-height: 24px;
}

/* The box beside its name, as RegionBoxes.vue has it. WCAG 2.5.8: 24px at least. */
.counted-form__set input[type="checkbox"] {
  flex: none;
  inline-size: 1.5rem;
  block-size: 1.5rem;
  min-height: 0;
  margin: 0;
  padding: 0;
}

.counted-form__ways {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
}
</style>
