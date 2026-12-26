<script setup lang="ts">
/**
 * The form of what a curriculum is counted by on the map (plan M4 A4; documentFacets.ts), the editors' alone. Where
 * another set something meanwhile, `stale` has the page read it again: what was changed here stays, to be saved anew.
 */
import { onMounted, ref, useId, watch } from "vue";

import { ApiError, setDocumentFacets, type DocumentFacets, type DocumentFacetsGiven } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import { carriedOver, changesOf, draftOf, givenBack, spanOk } from "@/documentFacets";
import { messages, t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";

const props = defineProps<{ documentId: string; facets: DocumentFacets }>();
const emit = defineEmits<{ saved: [facets: DocumentFacets]; stale: []; cancel: [] }>();

const id = useId();
const draft = ref(draftOf(props.facets));
const busy = ref(false);
const problem = ref<Notice | null>(null);
const first = ref<HTMLSelectElement | null>(null);
onMounted(() => first.value?.focus());

watch(
  () => props.facets,
  (now, before) => (draft.value = carriedOver(draft.value, before, now)),
);

const GRADES = Array.from({ length: 14 }, (_, grade) => grade);
const gradeWord = (grade: number): string => (grade === 0 ? t("documents.page.counted.beforeSchool") : String(grade));

async function send(given: DocumentFacetsGiven): Promise<void> {
  busy.value = true;
  problem.value = null;
  try {
    emit("saved", await setDocumentFacets(props.documentId, props.facets.specification_id, given));
  } catch (error) {
    problem.value = failureNotice(error, t("documents.page.counted.saveFailed"));
    if (error instanceof ApiError && error.code === "stale_revision") emit("stale");
  } finally {
    busy.value = false;
  }
}

function save(): void {
  if (busy.value) return;
  if (!spanOk(draft.value)) {
    problem.value = { text: t("documents.page.counted.wrongSpan"), failed: true };
    return;
  }
  const given = changesOf(props.facets, draft.value);
  if (given) void send(given);
  else problem.value = { text: t("documents.page.counted.nothing"), failed: true };
}

function giveBack(): void {
  const given = givenBack(props.facets);
  if (given && !busy.value) void send(given);
}
</script>

<template>
  <form class="counted-form" novalidate :aria-label="t('documents.page.counted.formLabel')" @submit.prevent="save">
    <p class="field__hint">{{ t("documents.page.counted.hint") }}</p>
    <div class="field-grid">
      <div class="field">
        <label :for="`${id}-subject`">{{ t("documents.page.counted.subject") }}</label>
        <select :id="`${id}-subject`" ref="first" v-model="draft.subject" class="form-select">
          <option value="">{{ t("documents.page.counted.unknown") }}</option>
          <option v-for="(name, subject) in messages.holdings.subjects" :key="subject" :value="subject">{{ name }}</option>
        </select>
      </div>
      <div class="field">
        <label :for="`${id}-from`">{{ t("documents.page.counted.from") }}</label>
        <select :id="`${id}-from`" v-model="draft.from" class="form-select">
          <option value="">{{ t("documents.page.counted.unknown") }}</option>
          <option v-for="grade in GRADES" :key="grade" :value="String(grade)">{{ gradeWord(grade) }}</option>
        </select>
      </div>
      <div class="field">
        <label :for="`${id}-to`">{{ t("documents.page.counted.to") }}</label>
        <select :id="`${id}-to`" v-model="draft.to" class="form-select">
          <option value="">{{ t("documents.page.counted.unknown") }}</option>
          <option v-for="grade in GRADES" :key="grade" :value="String(grade)">{{ gradeWord(grade) }}</option>
        </select>
      </div>
    </div>
    <fieldset class="counted-form__set">
      <legend>{{ t("documents.page.counted.schoolForm") }}</legend>
      <label v-for="(name, form) in messages.holdings.schoolForms" :key="form"><input v-model="draft.forms" type="checkbox" :value="form" /> {{ name }}</label>
    </fieldset>
    <fieldset class="counted-form__set">
      <legend>{{ t("holdings.filter.stage") }}</legend>
      <label v-for="(name, stage) in messages.holdings.stages" :key="stage"><input v-model="draft.stages" type="checkbox" :value="stage" /> {{ name }}</label>
    </fieldset>
    <p v-if="problem" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
    <div class="counted-form__ways">
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button type="submit" class="btn primary" :aria-disabled="busy || undefined">{{ t("documents.page.counted.save") }}</button>
      <button type="button" class="btn secondary" @click="emit('cancel')">{{ t("documents.page.counted.cancel") }}</button>
      <button v-if="givenBack(facets)" type="button" class="btn link" :aria-disabled="busy || undefined" @click="giveBack">
        {{ t("documents.page.counted.giveBack") }}
      </button>
    </div>
  </form>
</template>

<style scoped>
.counted-form {
  display: grid;
  gap: var(--space-2);
  max-width: var(--reading-width);
}

.counted-form p {
  margin: 0;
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
