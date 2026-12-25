<script setup lang="ts">
/**
 * The rights status of a register entry with its evidence and licence, set by an editor (plan M4v A7; backend
 * app/api/source_register.py). It shows the status as it is and, by the one chosen, what others see of a curriculum
 * published from the entry (publicationWords.ts) and how many are published already: for them it holds at once. No
 * status is proposed. A new one other than "ungeklärt" stands on evidence of its own: the old status's leaves the
 * field with it, and comes back with it; an open licence names the licence. What is missing is said at its field.
 *
 * A status that opens the wording asks once more. Only what changed is sent. Where the answer is lost the entry is
 * read again, and what is said is how it stands (answerLost.ts).
 */
import { computed, onMounted, ref, useId, watch } from "vue";

import { ApiError, getSource, listDocuments, updateSource, type RightsStatus, type SourceChange, type SourceDetail } from "@/api";
import { answerLost } from "@/answerLost";
import AppIcon from "@/components/AppIcon.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import NoticeText from "@/components/NoticeText.vue";
import { useFieldFaults, type Fault } from "@/fieldFaults";
import { requiredLabel } from "@/formWords";
import { messages, t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { opensWording, seenBy } from "@/publicationWords";
import { word } from "@/registerWords";

const props = defineProps<{ source: SourceDetail }>();
const emit = defineEmits<{ changed: [source: SourceDetail] }>();

type Field = "rights_evidence" | "license";
interface Draft {
  rights_status: RightsStatus;
  rights_evidence: string;
  license: string;
}

const STATUSES = Object.keys(messages.sources.rights) as RightsStatus[];
const id = useId();
const draftOf = (source: SourceDetail): Draft => ({
  rights_status: source.rights_status,
  rights_evidence: source.rights_evidence ?? "",
  license: source.license ?? "",
});
const draft = ref(draftOf(props.source));
const busy = ref(false);
const asking = ref(false);
const status = ref("");
const failure = ref<Notice | null>(null);
const submit = ref<HTMLElement | null>(null);

/** How many curricula of the entry are published; null: not read. An editor is told every document. */
const published = ref<number | null>(null);
const reading = ref(true);

async function count(): Promise<void> {
  try {
    published.value = (await listDocuments(props.source.id)).filter((one) => one.published_at).length;
  } catch {
    published.value = null; // said below; the form stands
  }
  reading.value = false;
}
onMounted(count);

const seen = computed(() => seenBy(props.source, draft.value.rights_status));
const concerned = computed(() => {
  if (published.value === null) return t("entryPage.rights.publishedUnknown");
  if (!published.value) return t("entryPage.rights.publishedNone");
  return t("entryPage.rights.publishedSome", { count: published.value });
});
const question = computed(() => [t("entryPage.rights.opens"), concerned.value].join(" "));
const isNew = computed(() => draft.value.rights_status !== props.source.rights_status);
const evidenceNeeded = computed(() => draft.value.rights_status !== "unklar");
const licenseNeeded = computed(() => draft.value.rights_status === "offen_lizenziert");

// the evidence of the status before is none of the new one's
watch(
  () => draft.value.rights_status,
  () => {
    const kept = props.source.rights_evidence ?? "";
    if (isNew.value && evidenceNeeded.value) {
      if (draft.value.rights_evidence === kept) draft.value.rights_evidence = "";
    } else if (!draft.value.rights_evidence) draft.value.rights_evidence = kept;
  },
);
watch(
  () => props.source,
  (now) => (draft.value = draftOf(now)),
);

const LABELS: Readonly<Record<Field, () => string>> = {
  rights_evidence: () => t("entryPage.facts.rightsEvidence"),
  license: () => t("entryPage.facts.license"),
};
const { faults, faultsAt, clear } = useFieldFaults<Field>({
  control: (field) => `${id}-${field}`,
  submit,
  say: (field, problem) => {
    status.value = sayAnew(status.value, t("documents.page.edition.fieldProblem", { field: LABELS[field](), problem }));
  },
});

function describedBy(field: Field): string {
  const hint = `${id}-${field}-hint`;
  return faults.value[field] ? `${hint} ${id}-${field}-error` : hint;
}

/** What differs from the entry; a new status brings its evidence even in the old one's words. */
function changes(): SourceChange {
  const evidence = draft.value.rights_evidence.trim();
  const license = draft.value.license.trim();
  return {
    ...(isNew.value ? { rights_status: draft.value.rights_status } : {}),
    ...((isNew.value && evidenceNeeded.value) || evidence !== (props.source.rights_evidence ?? "") ? { rights_evidence: evidence || null } : {}),
    ...(license !== (props.source.license ?? "") ? { license: license || null } : {}),
  };
}

function missing(): Fault<Field>[] {
  const found: Fault<Field>[] = [];
  if (evidenceNeeded.value && !draft.value.rights_evidence.trim()) found.push(["rights_evidence", t("entryPage.rights.evidenceMissing")]);
  if (licenseNeeded.value && !draft.value.license.trim()) found.push(["license", t("entryPage.rights.licenseMissing")]);
  return found;
}

async function onSubmit(): Promise<void> {
  if (busy.value) return; // the button stays focusable while busy, so it can be pressed again
  failure.value = null;
  status.value = "";
  clear();
  if (!Object.keys(changes()).length) {
    status.value = sayAnew(status.value, t("entryPage.rights.unchanged"));
    return;
  }
  const faulty = missing();
  if (faulty.length) return faultsAt(faulty);
  if (opensWording(draft.value.rights_status) && !opensWording(props.source.rights_status)) asking.value = true;
  else await save();
}

function saved(now: SourceDetail): void {
  status.value = sayAnew(status.value, t("entryPage.rights.saved"));
  emit("changed", now);
}

/** The answer did not come: how the entry stands by now. */
async function readAgain(sent: SourceChange, error: unknown): Promise<void> {
  try {
    const now = await getSource(props.source.id);
    if (Object.entries(sent).every(([name, value]) => now[name as keyof SourceChange] === value)) return saved(now);
    failure.value = failureNotice(error, t("entryPage.rights.saveFailed"));
  } catch {
    failure.value = failureNotice(error, t("entryPage.rights.saveUnknown"));
  }
}

async function save(): Promise<void> {
  asking.value = false;
  busy.value = true;
  const sent = changes();
  try {
    saved(await updateSource(props.source.id, sent));
  } catch (error) {
    const code = error instanceof ApiError ? error.code : undefined;
    // the entry changed meanwhile: its terms ask for more than they did
    if (code === "evidence_missing") await faultsAt([["rights_evidence", t("entryPage.rights.evidenceMissing")]]);
    else if (code === "license_missing") await faultsAt([["license", t("entryPage.rights.licenseMissing")]]);
    else if (answerLost(error)) await readAgain(sent, error);
    else failure.value = failureNotice(error, t("entryPage.rights.saveFailed"));
  }
  busy.value = false;
}
</script>

<template>
  <section aria-labelledby="source-rights">
    <!-- tabindex -1: where the link of a document's page leads -->
    <h2 id="source-rights" tabindex="-1">{{ t("entryPage.rights.heading") }}</h2>
    <form class="rights-form" novalidate @submit.prevent="onSubmit">
      <div class="field">
        <label :for="`${id}-status`">{{ t("entryPage.rights.status") }}</label>
        <select :id="`${id}-status`" v-model="draft.rights_status" data-test="rights-status" :aria-describedby="`${id}-seen`">
          <option v-for="one in STATUSES" :key="one" :value="one">{{ word(messages.sources.rights, one) }}</option>
        </select>
      </div>
      <div :id="`${id}-seen`" class="rights-form__seen">
        <p>{{ t("entryPage.rights.seen") }}</p>
        <ul data-test="seen">
          <li v-for="words in seen" :key="words">{{ words }}</li>
        </ul>
        <p v-if="!reading">{{ concerned }}</p>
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
          maxlength="2000"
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
          maxlength="200"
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
      <button ref="submit" type="submit" class="btn primary" :aria-disabled="busy || undefined">{{ t("entryPage.rights.save") }}</button>
      <!-- always in the page, so a screen reader hears each change of its text -->
      <p class="rights-form__status" role="status">{{ status }}</p>
    </form>
    <ConfirmDialog
      v-if="asking"
      :title="t('entryPage.rights.opensTitle')"
      :message="question"
      :confirm-label="t('entryPage.rights.save')"
      :danger="false"
      @confirm="save()"
      @cancel="asking = false"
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
