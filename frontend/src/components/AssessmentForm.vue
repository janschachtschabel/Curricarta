<script setup lang="ts">
/**
 * One assessment's fields (plan M3a J; backend POST /documents/{id}/assessments, PATCH /assessments/{id}): new under a
 * parent, or kept and changed on the revision it was read at - then only what changed is sent. Its parent - a
 * specification, a node of the outline, or an assessment but itself and its own parts -, its kind from the list, its
 * name, duration in whole minutes and weight in percent written the German way, whether it is graded, and the nodes
 * it assesses, searched for (RuleTargets.vue; with what it assesses beside them, kept): as assessmentDraft.ts writes and checks them. A field's problem stands at its field,
 * the entry kept; changed meanwhile, the assessment as it stands goes to the section, which shows it (`stale`), and is
 * said, a field the entry left taking its value, the entry kept for a second try; a
 * document closed meanwhile has the section read again (`changed`), and an entry stays, in words, to copy
 * (closedDraft.ts); an assessment gone the section says (`gone`). Cancelled over a draft,
 * it asks first. Opened, it takes the keyboard to its heading. It
 * tells the section whether a change is open (`dirty`, the leave guard).
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";

import { ApiError, addAssessment, editAssessment, type Assessment, type Assessments } from "@/api";
import { useClosedDraft } from "@/closedDraft";
import AppIcon from "@/components/AppIcon.vue";
import ClosedDraft from "@/components/ClosedDraft.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import NoticeText from "@/components/NoticeText.vue";
import RuleTargets from "@/components/RuleTargets.vue";
import { bothChanged } from "@/draftConflict";
import { FIELDS, changedFields, draftOf, enteredIn, fieldsOf, keptFields, kindsOf, parentsOf, rebased, targetsOf, type Field } from "@/assessmentDraft";
import { assessmentTitle } from "@/assessmentWords";
import { useFieldFaults } from "@/fieldFaults";
import { messages, t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { refusalText } from "@/refusals";
import { word } from "@/registerWords";
import { useRowNames } from "@/rowNames";
import { CLOSING, problemText } from "@/rowRefusals";

const props = defineProps<{
  documentId: string;
  read: Assessments;
  /** The assessment kept and changed; none for a new one. */
  assessment?: Assessment;
  /** A new one's parent, where it is added as a part of one. */
  parentId?: string;
}>();
const emit = defineEmits<{
  saved: [assessment: Assessment];
  stale: [current: Assessment];
  changed: [];
  gone: [];
  cancel: [];
  dirty: [open: boolean];
}>();

// the assessment gone: the section says so and reads again
const GONE = "no_assessment";
// the document gone: closed to a new one for good, the entry kept to copy
const DOCUMENT_GONE = "no_document";

const id = useId();
const base = ref(props.assessment);
const draft = ref(draftOf(props.assessment, props.parentId));
const start = ref(draftOf(props.assessment, props.parentId));
const busy = ref(false);
const discarding = ref(false); // cancelled over a draft: asked first
const status = ref("");
const failure = ref<Notice | null>(null);
const submit = ref<HTMLElement | null>(null);
const headingRef = ref<HTMLElement | null>(null);
const closedNotice = ref<InstanceType<typeof ClosedDraft> | null>(null);
// each field's label and hint, by its key
const labels: Readonly<Record<Field, string>> = messages.documents.page.assessments.fields;
const hints: Readonly<Record<Field, string>> = messages.documents.page.assessments.hints;

const heading = computed(() => {
  if (base.value) return t("documents.page.assessments.editHeading", { title: assessmentTitle(base.value) });
  const parent = props.read.assessments.find((one) => one.id === props.parentId);
  return parent ? t("documents.page.assessments.addPartHeading", { title: assessmentTitle(parent) }) : t("documents.page.assessments.addHeading");
});
const parents = computed(() => parentsOf(props.read, base.value));
const targets = computed(() => targetsOf(props.read, base.value));
const kinds = computed(() => kindsOf(props.read, base.value));
const nameOf = useRowNames(() => [...(base.value?.targets ?? []), ...targets.value]);

// read anew, or changed meanwhile: the entry goes on from how it stands now - said where both changed a field
function rebase(now: Assessment | undefined): void {
  if (!now || !base.value || now.revision <= base.value.revision) return;
  const began = draftOf(now);
  if (bothChanged(draft.value, start.value, began)) changedMeanwhile();
  draft.value = rebased(draft.value, start.value, began);
  start.value = began;
  base.value = now;
}
watch(() => props.assessment, rebase);

function changedMeanwhile(): void {
  failure.value = { text: sayAnew(failure.value?.text ?? "", t("documents.page.assessments.changedMeanwhile")), failed: true };
}

const { faults, faultsAt, clear } = useFieldFaults<Field>({
  control: (field) => `${id}-${field}`,
  submit,
  say: (field, problem) => {
    status.value = sayAnew(status.value, t("documents.page.assessments.fieldProblem", { field: labels[field], problem }));
  },
});

function describedBy(field: Field): string {
  return faults.value[field] ? `${id}-${field}-hint ${id}-${field}-error` : `${id}-${field}-hint`;
}

const entered = computed(() => enteredIn(draft.value, start.value));
const dirty = computed(() => Object.keys(entered.value).length > 0);
const { keptUnder, ownRefusal, refuse: closeOn } = useClosedDraft(
  () => props.read,
  () => dirty.value,
  { notice: closedNotice, failure, status, submit, questions: [discarding], changedMeanwhile: t("documents.page.assessments.changedMeanwhile") },
);
watch(dirty, (open) => emit("dirty", open), { immediate: true });
// the button that opened it goes while it is open: the keyboard comes here, its heading naming it
onMounted(() => headingRef.value?.focus());
onBeforeUnmount(() => emit("dirty", false));

function cancelled(): void {
  if (dirty.value) discarding.value = true;
  else emit("cancel");
}

async function onSubmit(): Promise<void> {
  if (busy.value) return; // the button stays focusable while busy, so it can be pressed again
  failure.value = null;
  clear();
  const [fields, problems] = fieldsOf(draft.value);
  if (problems.length) {
    await faultsAt(problems);
    return;
  }
  const changes = base.value ? changedFields(fields, start.value) : fields;
  if (!Object.keys(changes).length) {
    status.value = sayAnew(status.value, t("documents.page.assessments.unchanged"));
    return;
  }
  busy.value = true;
  try {
    const saved = base.value
      ? await editAssessment(base.value.id, base.value.revision, changes)
      : await addAssessment(props.documentId, fields);
    emit("saved", saved);
  } catch (error) {
    await refused(error);
  } finally {
    busy.value = false;
  }
}

async function refused(error: unknown): Promise<void> {
  const code = error instanceof ApiError ? error.code : undefined;
  const details = error instanceof ApiError ? error.details : {};
  const field = typeof details.field === "string" ? (details.field.replace(/\[\d+\]$/, "") as Field) : null;
  if (code === "invalid_field" && field && FIELDS.includes(field)) {
    await faultsAt([[field, problemText(details.problem)]]);
  } else if (code === "stale_revision" && typeof details.current === "object" && details.current !== null) {
    rebase(details.current as Assessment);
    emit("stale", details.current as Assessment);
    if (!failure.value) changedMeanwhile();
  } else if (code === GONE) {
    emit("gone");
  } else if (code && (code === DOCUMENT_GONE || CLOSING.has(code))) {
    failure.value = { text: refusalText(code) ?? t("documents.page.assessments.saveFailed"), failed: true };
    closeOn(code);
    await nextTick();
    closedNotice.value?.focus();
    emit("changed");
  } else {
    failure.value = failureNotice(error, t("documents.page.assessments.saveFailed"));
  }
}
</script>

<template>
  <ClosedDraft v-if="keptUnder" ref="closedNotice" :code="keptUnder" :fields="keptFields(read, base, draft.targets, nameOf)"
    :changes="entered" :labels="labels" :title="heading" :quiet="!ownRefusal" />
  <form v-else class="assessment-form" novalidate @submit.prevent="onSubmit">
    <!-- tabindex -1: where the keyboard goes as the form opens -->
    <h4 ref="headingRef" tabindex="-1">{{ heading }}</h4>
    <div class="field">
      <label :for="`${id}-parent_id`">{{ labels.parent_id }}</label>
      <select :id="`${id}-parent_id`" v-model="draft.parent_id" aria-required="true" :aria-invalid="faults.parent_id !== undefined || undefined"
        :aria-describedby="describedBy('parent_id')">
        <option value="">{{ t("documents.page.assessments.choose") }}</option>
        <optgroup v-for="group in parents" :key="group.group" :label="word(messages.documents.page.assessments.groups, group.group)">
          <option v-for="option in group.options" :key="option.id" :value="option.id">{{ option.label }}</option>
        </optgroup>
      </select>
      <p v-if="faults.parent_id !== undefined" :id="`${id}-parent_id-error`" class="field__error"><AppIcon name="warning" /> {{ faults.parent_id }}</p>
      <p :id="`${id}-parent_id-hint`" class="field__hint">{{ hints.parent_id }}</p>
    </div>
    <div class="field">
      <label :for="`${id}-assessment_kind`">{{ labels.assessment_kind }}</label>
      <select :id="`${id}-assessment_kind`" v-model="draft.assessment_kind" aria-required="true"
        :aria-invalid="faults.assessment_kind !== undefined || undefined" :aria-describedby="describedBy('assessment_kind')">
        <option value="">{{ t("documents.page.assessments.choose") }}</option>
        <option v-for="kind in kinds" :key="kind.id" :value="kind.id">{{ kind.label }}</option>
      </select>
      <p v-if="faults.assessment_kind !== undefined" :id="`${id}-assessment_kind-error`" class="field__error">
        <AppIcon name="warning" /> {{ faults.assessment_kind }}
      </p>
      <p :id="`${id}-assessment_kind-hint`" class="field__hint">{{ hints.assessment_kind }}</p>
    </div>
    <div v-for="field in ['label', 'duration_minutes', 'weight_percent'] as const" :key="field" class="field">
      <label :for="`${id}-${field}`">{{ labels[field] }}</label>
      <input :id="`${id}-${field}`" v-model="draft[field]" type="text" :maxlength="field === 'label' ? 1000 : 20" autocomplete="off"
        :inputmode="field === 'label' ? undefined : 'decimal'" :aria-invalid="faults[field] !== undefined || undefined"
        :aria-describedby="describedBy(field)" />
      <p v-if="faults[field] !== undefined" :id="`${id}-${field}-error`" class="field__error"><AppIcon name="warning" /> {{ faults[field] }}</p>
      <p :id="`${id}-${field}-hint`" class="field__hint">{{ hints[field] }}</p>
    </div>
    <div class="field">
      <label :for="`${id}-graded`">{{ labels.graded }}</label>
      <select :id="`${id}-graded`" v-model="draft.graded" :aria-describedby="describedBy('graded')">
        <option value="">{{ t("documents.page.assessments.gradedUnknown") }}</option>
        <option value="yes">{{ t("documents.page.assessments.yes") }}</option>
        <option value="no">{{ t("documents.page.assessments.no") }}</option>
      </select>
      <p :id="`${id}-graded-hint`" class="field__hint">{{ hints.graded }}</p>
    </div>
    <RuleTargets
      v-model="draft.targets"
      class="assessment-form__targets"
      :label="labels.targets"
      :targets="targets"
      :name-of="nameOf"
      :hint="targets.length ? hints.targets : t('documents.page.assessments.noChoices')"
      :control-id="`${id}-targets`"
      :error="faults.targets ?? null"
    />
    <p v-if="failure" class="field__error assessment-form__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="failure" /></p>
    <div class="assessment-form__actions">
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button ref="submit" type="submit" class="btn primary" :aria-label="t('documents.page.assessments.saveNamed', { title: heading })"
        :aria-disabled="busy || undefined">
        {{ t("documents.page.assessments.save") }}
      </button>
      <button type="button" class="btn secondary" @click="cancelled">{{ t("documents.page.assessments.cancel") }}</button>
    </div>
    <!-- always in the page, so a screen reader hears each change of its text -->
    <p class="assessment-form__status" role="status">{{ status }}</p>
    <ConfirmDialog
      v-if="discarding"
      :title="t('documents.page.assessments.discardTitle')"
      :message="t('documents.page.assessments.discardMessage')"
      :confirm-label="t('documents.page.assessments.discardConfirm')"
      :cancel-label="t('documents.page.assessments.discardCancel')"
      @confirm="(discarding = false), emit('cancel')"
      @cancel="discarding = false"
    />
  </form>
</template>

<style scoped>
.assessment-form {
  display: grid;
  gap: var(--space-2);
  justify-items: start;
  max-width: var(--reading-width);
}

.assessment-form .field,
.assessment-form__targets {
  justify-self: stretch;
}

/* a long name of a parent or a kind does not widen the page: the select keeps to the form (SC 1.4.10) */
.assessment-form select {
  max-inline-size: 100%;
}

.assessment-form h4,
.assessment-form__error,
.assessment-form__status {
  margin: 0;
}

.assessment-form__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

/* Empty, it takes no room - as a cell of the grid its gap would stand twice - but stays in the page. */
.assessment-form__status:empty {
  position: absolute;
}
</style>
