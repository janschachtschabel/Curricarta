<script setup lang="ts">
/**
 * A document's work, set by an editor while the document has none and no IRI (plan M1 9.10, Paket 9d1 N5;
 * documentMeta.ts): one there is, looked up by its title as it is typed (SearchPicker; plan M4v A5), or a new one, its
 * title, its land and the short title its IRI takes. What is missing or a short title the IRI cannot take is said at
 * its field before anything is sent - the keyboard taken there from the button or from nothing, else the problem said
 * where the keyboard rests (Enter pressed in that field). Set, the section is told (`saved`): the form goes with the
 * work, the section says it, and nothing more is sent meanwhile; the server's problem with a field stands at that
 * field; a document named or frozen meanwhile is said and read again (`changed`), another refusal said.
 */
import { computed, nextTick, ref, useId, watch } from "vue";

import { findWorks, type CurriculumDocument, type DocumentWork } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import SearchPicker from "@/components/SearchPicker.vue";
import { saveWork, shortTitleOk, workWords } from "@/documentMeta";
import { requiredLabel } from "@/formWords";
import { useFieldFaults, type Fault } from "@/fieldFaults";
import { messages, t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import type { Notice } from "@/notice";
import { refusalText } from "@/refusals";
import { MAX_SEARCH_SIGNS } from "@/registerFilters";
import { word } from "@/registerWords";
import { MOST_FOUND, useWordSearch } from "@/wordSearch";

const props = defineProps<{ document: CurriculumDocument }>();
const emit = defineEmits<{ saved: []; changed: [] }>();

type Field = "work_id" | "title" | "region" | "short_title";

const REGIONS = Object.keys(messages.sources.countries);
const id = useId();
const mode = ref<"existing" | "new">("existing");
const words = ref("");
const chosen = ref<DocumentWork | null>(null);
// other words, another choice: what is sent is what the field stands for
watch(words, () => (chosen.value = null));
// the answers that did not hold every work of the title
const cut = new WeakSet<DocumentWork[]>();
const { hits, searching, failure: searchFailure, ask, rest } = useWordSearch(
  words,
  async (asked) => {
    const { works, truncated } = await findWorks(asked, MOST_FOUND);
    if (truncated) cut.add(works);
    return works;
  },
  t("interpretation.picker.failed"),
  MAX_SEARCH_SIGNS,
);
const found = computed(() => {
  if (chosen.value) return t("documents.page.edition.workPicked", { work: workWords(chosen.value) });
  if (!hits.value) return "";
  const count = hits.value.length;
  if (!count) return t("documents.page.edition.workFoundNone");
  return t(cut.has(hits.value) ? "documents.page.edition.workFoundMost" : "documents.page.edition.workFound", { count });
});
/** The work chosen, the field holding its name: set there after what the words' change let go. */
async function choose(work: DocumentWork): Promise<void> {
  words.value = work.title;
  await nextTick();
  if (words.value !== work.title) return; // typed on meanwhile
  rest();
  chosen.value = work;
}
const fresh = ref({ title: "", region: "", short_title: "" });
const busy = ref(false);
const status = ref("");
const submit = ref<HTMLElement | null>(null);
// one of the whole form, above the button; a field's problem stands at the field (faults below)
const failure = ref<Notice | null>(null);

function regionWord(code: string): string {
  return word(messages.sources.countries, code);
}

/** The field's hint where it has one, and its error where it has one. */
function describedBy(field: Field, hint = false): string | undefined {
  const ids = [hint ? `${id}-${field}-hint` : "", faults.value[field] ? `${id}-${field}-error` : ""];
  return ids.filter(Boolean).join(" ") || undefined;
}

// each field's name, said with its problem where the keyboard stays elsewhere
const LABELS: Readonly<Record<Field, () => string>> = {
  work_id: () => t("documents.page.edition.workChosen"),
  title: () => t("documents.page.edition.workTitle"),
  region: () => t("documents.page.edition.workRegion"),
  short_title: () => t("documents.page.edition.workShortTitle"),
};

// Every field's problem at its field (fieldFaults.ts); where the keyboard stays elsewhere, the first is said
const { faults, faultsAt, clear } = useFieldFaults<Field>({
  control: (field) => `${id}-${field}`,
  submit,
  say: (field, problem) => {
    status.value = sayAnew(status.value, t("documents.page.edition.fieldProblem", { field: LABELS[field](), problem }));
  },
});

async function faultAt(...found: Fault<Field>[]): Promise<void> {
  failure.value = null;
  await faultsAt(found);
}

/** What is missing or wrong before anything is sent, every field of it; none where the form may go. */
function unready(): Fault<Field>[] {
  if (mode.value === "existing") return chosen.value ? [] : [["work_id", t("documents.page.edition.workChoose")]];
  const found: Fault<Field>[] = [];
  if (!fresh.value.title.trim()) found.push(["title", t("documents.tree.problems.required")]);
  if (!fresh.value.region) found.push(["region", t("documents.page.edition.workRegionChoose")]);
  if (!shortTitleOk(fresh.value.short_title)) found.push(["short_title", t("documents.page.edition.workShortTitleBad")]);
  return found;
}

async function onSubmit(): Promise<void> {
  if (busy.value) return; // the button stays focusable while busy, so it can be pressed again
  const missing = unready();
  if (missing.length) return faultAt(...missing);
  clear();
  failure.value = null;
  busy.value = true;
  const work =
    mode.value === "existing"
      ? { work_id: chosen.value?.id ?? "" }
      : { title: fresh.value.title.trim(), region: fresh.value.region, short_title: fresh.value.short_title };
  const done = await saveWork(props.document.id, work);
  if (done.outcome === "saved") {
    emit("saved"); // busy until the form goes with the work: a second press would set it again
    return;
  }
  busy.value = false;
  if (done.outcome === "invalid") {
    const field = (["title", "region", "short_title"] as const).find((one) => one === done.field);
    if (field) await faultAt([field, done.problem]);
    else failure.value = { text: done.problem, failed: true };
  } else if (done.outcome === "failed") {
    failure.value = done.problem;
  } else {
    failure.value = { text: refusalText(done.code) ?? t("documents.page.edition.workFailed"), failed: true };
    if (done.outcome === "closed") emit("changed");
  }
}
</script>

<template>
  <form class="work-form" novalidate @submit.prevent="onSubmit">
    <h3>{{ t("documents.page.edition.workHeading") }}</h3>
    <p class="field__hint">{{ t("documents.page.edition.workIntro") }}</p>
    <fieldset class="work-form__choice">
      <legend>{{ t("documents.page.edition.workWhich") }}</legend>
      <label><input v-model="mode" type="radio" value="existing" /> {{ t("documents.page.edition.workExisting") }}</label>
      <label><input v-model="mode" type="radio" value="new" /> {{ t("documents.page.edition.workNew") }}</label>
    </fieldset>
    <div v-if="mode === 'existing'" class="work-form__search">
      <SearchPicker
        v-model="words"
        :field="{ id: `${id}-work_id`, invalid: Boolean(faults.work_id) }"
        :label="requiredLabel(t('documents.page.edition.workChosen'))"
        :list-label="t('documents.page.edition.workList')"
        :hits="hits"
        :status="found"
        :searching="searching"
        :failure="searchFailure"
        :note="describedBy('work_id')"
        :most="MAX_SEARCH_SIGNS"
        @choose="choose"
        @again="ask()"
      >
        <template #default="{ hit }"><bdi>{{ workWords(hit) }}</bdi></template>
      </SearchPicker>
      <p v-if="faults.work_id" :id="`${id}-work_id-error`" class="field__error">
        <AppIcon name="warning" /> {{ faults.work_id }}
      </p>
    </div>
    <template v-else>
      <div class="field">
        <label :for="`${id}-title`">{{ requiredLabel(t("documents.page.edition.workTitle")) }}</label>
        <input
          :id="`${id}-title`"
          aria-required="true"
          v-model="fresh.title"
          type="text"
          maxlength="1000"
          autocomplete="off"
          :aria-invalid="Boolean(faults.title) || undefined"
          :aria-describedby="describedBy('title')"
        />
        <p v-if="faults.title" :id="`${id}-title-error`" class="field__error">
          <AppIcon name="warning" /> {{ faults.title }}
        </p>
      </div>
      <div class="field">
        <label :for="`${id}-region`">{{ requiredLabel(t("documents.page.edition.workRegion")) }}</label>
        <select
          :id="`${id}-region`"
          aria-required="true"
          v-model="fresh.region"
          :aria-invalid="Boolean(faults.region) || undefined"
          :aria-describedby="describedBy('region')"
        >
          <option value="">{{ t("documents.page.edition.workRegionPlaceholder") }}</option>
          <option v-for="code in REGIONS" :key="code" :value="code">{{ regionWord(code) }}</option>
        </select>
        <p v-if="faults.region" :id="`${id}-region-error`" class="field__error">
          <AppIcon name="warning" /> {{ faults.region }}
        </p>
      </div>
      <div class="field">
        <label :for="`${id}-short_title`">{{ requiredLabel(t("documents.page.edition.workShortTitle")) }}</label>
        <input
          :id="`${id}-short_title`"
          aria-required="true"
          v-model="fresh.short_title"
          type="text"
          maxlength="200"
          autocomplete="off"
          spellcheck="false"
          :aria-invalid="Boolean(faults.short_title) || undefined"
          :aria-describedby="describedBy('short_title', true)"
        />
        <p v-if="faults.short_title" :id="`${id}-short_title-error`" class="field__error">
          <AppIcon name="warning" /> {{ faults.short_title }}
        </p>
        <p :id="`${id}-short_title-hint`" class="field__hint">{{ t("documents.page.edition.workShortTitleHint") }}</p>
      </div>
    </template>
    <p v-if="failure" class="field__error work-form__error" role="alert">
      <AppIcon name="warning" /> <NoticeText :notice="failure" />
    </p>
    <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
    <button ref="submit" type="submit" class="btn secondary" :aria-disabled="busy || undefined">
      {{ t("documents.page.edition.workSave") }}
    </button>
    <!-- always in the page, so a screen reader hears a field's problem said where the keyboard stayed -->
    <p class="visually-hidden" role="status">{{ status }}</p>
  </form>
</template>

<style scoped>
.work-form {
  display: grid;
  gap: var(--space-2);
  justify-items: start;
  max-width: var(--reading-width);
}

.work-form .field,
.work-form__search {
  justify-self: stretch;
}

.work-form h3,
.work-form p,
.work-form__choice {
  margin: 0;
}

/* a fieldset without the browser's grooved frame, as every other one */
.work-form__choice {
  padding: 0;
  border: 0;
  min-inline-size: 0;
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.work-form__choice label {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  min-height: 24px;
}

/* The radio beside its name, as .regions__box has it (RegionBoxes.vue): the rule for every input would stretch it across
   the label and push the name to the next line. WCAG 2.5.8: 24px at least. */
.work-form__choice input[type="radio"] {
  flex: none;
  inline-size: 1.5rem;
  block-size: 1.5rem;
  min-height: 0;
  margin: 0;
  padding: 0;
}
</style>
