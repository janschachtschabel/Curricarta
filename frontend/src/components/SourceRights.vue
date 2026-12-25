<script setup lang="ts">
/**
 * The rights status of a register entry with its evidence and licence, set by an editor (plan M4v A7; rightsDraft.ts).
 * It shows the status as it is and, by the one chosen, what others see of a curriculum published from the entry
 * (publicationWords.ts) and how many are published already: for them it holds at once. No status is proposed. A new one
 * other than "ungeklärt" stands on evidence of its own: the old status's leaves the field with it, and comes back with
 * it; an open licence names the licence. What is missing is said at its field. How it is saved, and what is asked and
 * read again before: rightsSaving.ts. What is entered and not saved is asked about before the page is left.
 */
import { computed, ref, useId, watch } from "vue";

import type { RightsStatus, SourceDetail } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import NoticeText from "@/components/NoticeText.vue";
import { useFieldFaults } from "@/fieldFaults";
import { requiredLabel } from "@/formWords";
import { messages, t } from "@/i18n/de";
import { useLeaveGuard } from "@/leaveGuard";
import { sayAnew } from "@/liveRegion";
import { isBrought, opensWording, seenBy } from "@/publicationWords";
import { word } from "@/registerWords";
import { changesOf, draftOf, follow, MOST, needsEvidence, needsLicense, type RightsField } from "@/rightsDraft";
import { useRightsSaving } from "@/rightsSaving";

const props = defineProps<{ source: SourceDetail }>();
const emit = defineEmits<{ changed: [source: SourceDetail] }>();

const STATUSES = Object.keys(messages.sources.rights) as RightsStatus[];
const id = useId();
const draft = ref(draftOf(props.source));
const status = ref("");
const submitButton = ref<HTMLElement | null>(null);

const seen = computed(() => seenBy(props.source, draft.value.rights_status));
/** An open status opens the register's own file by itself (backend app/db/access.py). */
const fileOpen = computed(() => opensWording(draft.value.rights_status) && props.source.file !== null && !isBrought(props.source));
/** Said aloud as another status is chosen. */
const effect = ref("");

function told(): void {
  effect.value = [seen.value[0], ...(fileOpen.value ? [t("entryPage.rights.fileOpen")] : [])].join(" ");
}

/** What was said of the last saving is not said of what is changed since. */
function touched(): void {
  status.value = "";
}
const evidenceNeeded = computed(() => needsEvidence(draft.value));
const licenseNeeded = computed(() => needsLicense(draft.value));

// the evidence of the status before is none of the new one's, nor is the name of an open licence that of a closed status
watch(
  () => draft.value.rights_status,
  (chosen) => {
    const kept = props.source.rights_evidence ?? "";
    if (chosen !== props.source.rights_status && evidenceNeeded.value) {
      if (draft.value.rights_evidence === kept) draft.value.rights_evidence = "";
    } else if (!draft.value.rights_evidence) draft.value.rights_evidence = kept;
    if (props.source.rights_status !== "offen_lizenziert") return;
    const license = props.source.license ?? "";
    if (chosen === "offen_lizenziert") draft.value.license ||= license;
    else if (draft.value.license === license) draft.value.license = "";
  },
);
watch(
  () => props.source,
  (now, before) => (draft.value = follow(draft.value, draftOf(before), now)),
);

const LABELS: Readonly<Record<RightsField, () => string>> = {
  rights_evidence: () => t("entryPage.facts.rightsEvidence"),
  license: () => t("entryPage.facts.license"),
};
const { faults, faultsAt, clear } = useFieldFaults<RightsField>({
  control: (field) => `${id}-${field}`,
  submit: submitButton,
  say: (field, problem) => {
    status.value = sayAnew(status.value, t("documents.page.edition.fieldProblem", { field: LABELS[field](), problem }));
  },
});
const { busy, failure, asking, reading, concerned, question, submit, answer } = useRightsSaving({
  source: () => props.source,
  draft,
  status,
  faultsAt,
  clear,
  changed: (now) => emit("changed", now),
});
const { leaving, answer: leave } = useLeaveGuard(() => Object.keys(changesOf(draft.value, props.source)).length > 0);

function describedBy(field: RightsField): string {
  const hint = `${id}-${field}-hint`;
  return faults.value[field] ? `${hint} ${id}-${field}-error` : hint;
}
</script>

<template>
  <section aria-labelledby="source-rights">
    <!-- tabindex -1: where the link of a document's page leads -->
    <h2 id="source-rights" tabindex="-1">{{ t("entryPage.rights.heading") }}</h2>
    <form class="rights-form" novalidate @submit.prevent="submit" @input="touched" @change="touched">
      <div class="field">
        <label :for="`${id}-status`">{{ t("entryPage.rights.status") }}</label>
        <select
          :id="`${id}-status`"
          v-model="draft.rights_status"
          data-test="rights-status"
          :aria-describedby="fileOpen ? `${id}-seen-0 ${id}-file-open` : `${id}-seen-0`"
          @change="told"
        >
          <option v-for="one in STATUSES" :key="one" :value="one">{{ word(messages.sources.rights, one) }}</option>
        </select>
      </div>
      <p class="visually-hidden" role="status" data-test="rights-effect">{{ effect }}</p>
      <div class="rights-form__seen">
        <p>{{ t("entryPage.rights.seen") }}</p>
        <ul data-test="seen">
          <li v-for="(words, at) in seen" :id="`${id}-seen-${at}`" :key="at">{{ words }}</li>
        </ul>
        <p v-if="!reading">{{ concerned }}</p>
        <p v-if="fileOpen" :id="`${id}-file-open`" data-test="file-open">{{ t("entryPage.rights.fileOpen") }}</p>
      </div>
      <div class="field">
        <label :for="`${id}-rights_evidence`">{{
          evidenceNeeded ? requiredLabel(t("entryPage.facts.rightsEvidence")) : t("entryPage.facts.rightsEvidence")
        }}</label>
        <textarea
          :id="`${id}-rights_evidence`"
          v-model="draft.rights_evidence"
          data-test="rights-evidence"
          rows="3"
          :maxlength="MOST.rights_evidence"
          :aria-required="evidenceNeeded || undefined"
          :aria-invalid="faults.rights_evidence !== undefined || undefined"
          :aria-describedby="describedBy('rights_evidence')"
        ></textarea>
        <p v-if="faults.rights_evidence" :id="`${id}-rights_evidence-error`" class="field__error">
          <AppIcon name="warning" /> {{ faults.rights_evidence }}
        </p>
        <p :id="`${id}-rights_evidence-hint`" class="field__hint">{{ t("entryPage.rights.evidenceHint") }}</p>
      </div>
      <div class="field">
        <label :for="`${id}-license`">{{ licenseNeeded ? requiredLabel(t("entryPage.facts.license")) : t("entryPage.facts.license") }}</label>
        <input
          :id="`${id}-license`"
          v-model="draft.license"
          data-test="rights-license"
          type="text"
          :maxlength="MOST.license"
          autocomplete="off"
          :aria-required="licenseNeeded || undefined"
          :aria-invalid="faults.license !== undefined || undefined"
          :aria-describedby="describedBy('license')"
        />
        <p v-if="faults.license" :id="`${id}-license-error`" class="field__error"><AppIcon name="warning" /> {{ faults.license }}</p>
        <p :id="`${id}-license-hint`" class="field__hint">{{ t("entryPage.rights.licenseHint") }}</p>
      </div>
      <p v-if="failure" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="failure" /></p>
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button ref="submitButton" type="submit" class="btn primary" :aria-disabled="busy || undefined">{{ t("entryPage.rights.save") }}</button>
      <!-- always in the page, so a screen reader hears each change of its text -->
      <p class="rights-form__status" role="status" data-test="rights-said">{{ status }}</p>
    </form>
    <ConfirmDialog
      v-if="asking"
      :title="t('entryPage.rights.opensTitle')"
      :message="question"
      :confirm-label="t('entryPage.rights.save')"
      :danger="false"
      @confirm="answer(true)"
      @cancel="answer(false)"
    />
    <ConfirmDialog
      v-if="leaving"
      :title="t('conceptReview.leave.title')"
      :message="t('entryPage.rights.leave')"
      :confirm-label="t('conceptReview.leave.confirm')"
      :cancel-label="t('conceptReview.leave.cancel')"
      @confirm="leave(true)"
      @cancel="leave(false)"
    />
  </section>
</template>

<style scoped>
.rights-form {
  display: grid;
  gap: var(--space-2);
  justify-items: start;
  max-width: var(--reading-width);
}

.rights-form .field {
  justify-self: stretch;
}

.rights-form > p,
.rights-form__seen p,
.rights-form__seen ul {
  margin: 0;
}

.rights-form__seen,
.rights-form__seen ul {
  display: grid;
  gap: var(--space-1);
}

.rights-form__seen ul {
  padding-inline-start: var(--space-3);
}

/* Empty, it takes no room - as a cell of the grid its gap would stand twice - but stays in the page. */
.rights-form__status:empty {
  position: absolute;
}
</style>
