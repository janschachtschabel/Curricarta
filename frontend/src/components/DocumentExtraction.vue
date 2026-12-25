<script setup lang="ts">
/**
 * A document's extraction, on its page (plan M1 7.5, 7a): the one waiting or running followed
 * and cancelled here (JobProgress), one that ended - done, failed, cancelled - started again by
 * the document's owner, going on where it stopped. Its job is named only to whom may follow it,
 * its owner and the admins (backend app/api/documents.py); another who reads the document - an
 * editor - and one whose job is gone from them read its state from the document, asked after as
 * a job is (jobWatch.ts) until it is no longer waiting or running.
 *
 * Started, ended - followed or asked after: said once in a region that is there from the start;
 * JobProgress shows its states without announcing them, the region going with it once the job
 * has ended. Each step the followed job moves to - a stage, not each package it counts - is said
 * there once, and the page is told of every progress (`progressed`: its work packages are read
 * again). The page reads the document again when the extraction has moved on (`changed`),
 * and the keyboard goes to the section's heading where what it rested on went with the state it
 * belonged to. `led`: the start form led here to an extraction that ran already for the file.
 *
 * The document's job may be a repair (started beside its findings, DocumentFindings.vue) or a check
 * (the tree's TreeTools.vue): it is followed here alike, named as one and said as one where a start met
 * it (documentJobs.ts). A frozen document and a draft copy are not extracted (Paket 9d1 N8): no start is
 * offered there, the page says why. A document imported from a MEM plan (plan M2-8, A9) is not
 * extracted either: its import is followed here, and one that ended before writing the tree
 * (`imported`: its run IM is not done) is started again by the redaktion or an admin - whoever owns it.
 * Whether a job of the document waits or runs -
 * followed, asked after, or started here and not yet read with the document - the page is told
 * (`busy`): no repair is offered beside it.
 */
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";

import {
  ApiError,
  getDocument,
  startExtraction,
  startMemImport,
  type CurriculumDocument,
  type Job,
  type JobProgressNote,
  type JobStatus,
} from "@/api";
import { isolate } from "@/bidi";
import AppIcon from "@/components/AppIcon.vue";
import JobProgress from "@/components/JobProgress.vue";
import NoticeText from "@/components/NoticeText.vue";
import { isLost } from "@/conceptRefusals";
import { jobLabel, lastStatus, startedWords } from "@/documentJobs";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";
import { progressText } from "@/jobProgress";
import { askWithBackoff, hasEnded, mayAskAgain, type JobWatch } from "@/jobWatch";
import { sayAnew } from "@/liveRegion";
import type { Notice } from "@/notice";
import { isEditor } from "@/session";
import { startNotice } from "@/startNotice";

const props = defineProps<{
  document: CurriculumDocument;
  led?: boolean;
  /** An import whose run IM is done: its tree is written, there is nothing to start again. */
  imported?: boolean;
}>();
const emit = defineEmits<{ changed: []; progressed: []; busy: [busy: boolean] }>();

/** The job a start from here gave back, followed until the page reads the document again -
 * once it has ended too, so its end shows until the document says how the extraction stands. */
const started = ref<string | null>(null);
// its kind: a start gives back the document's repair where one waits or runs
const startedKind = ref("");
/** The document's job that answered 404 or 403: its state is read from the document instead. */
const lost = ref<string | null>(null);
const starting = ref(false);
const startFailure = ref<Notice | null>(null);
const status = ref("");
const section = ref<HTMLElement | null>(null);
const heading = ref<HTMLElement | null>(null);
// the keyboard was in the section when the extraction moved on: it stays there once it has
let focusWasHere = false;
// no answer came to a start: the document read again tells whether its job runs
let startLost = false;
let asking: JobWatch | null = null;
// the step of the followed job said last: a count within it is shown, not said
let stepSaid = "";

const latest = computed(() => props.document.extraction);
const open = computed(() => latest.value !== null && !hasEnded(latest.value.status));
/** The job this reader follows: the one just started, else the document's open one, if theirs. */
const followed = computed(() => {
  if (started.value) return started.value;
  const job = latest.value?.job_id;
  return open.value && job && job !== lost.value ? job : null;
});
/** Waiting or running with no job to follow: the status the document gives, asked after. */
const unfollowed = computed(() => open.value && followed.value === null);
// a job followed anew - started again, or the document's next - has said no step yet, though it
// may begin at the one the job before ended on
watch(followed, () => {
  stepSaid = "";
});
// the job followed is named by its kind: the one a start gave back, else the document's
const label = computed(() => jobLabel(started.value ? startedKind.value : (latest.value?.kind ?? "")));
/** How the last job ended, and why where it failed: the document names the code to every reader. */
const lastLine = computed(() => {
  // an import has no extraction: none said of it, and nothing above the words that it wrote its tree
  if (!latest.value) return props.document.mem ? (props.imported ? "" : t("mem.job.none")) : t("documents.page.none");
  const line = lastStatus(latest.value);
  return latest.value.status === "failed" ? `${line}. ${jobFailureText(latest.value.error_code)}` : line;
});
watch(
  () => followed.value !== null || unfollowed.value,
  (busy) => emit("busy", busy),
  { immediate: true },
);

function say(message: string): void {
  status.value = sayAnew(status.value, message);
}

function stateLine(status: JobStatus): string {
  return t("jobs.announce", { label: isolate(label.value), status: t(`jobs.status.${status}`) });
}

function outcome(job: Job): string {
  const line = stateLine(job.status);
  return job.status === "failed" ? `${line}. ${jobFailureText(job.error_code)}` : line;
}

function movedOn(): void {
  focusWasHere = section.value?.contains(document.activeElement) ?? false;
  emit("changed");
}

function onProgress(progress: JobProgressNote): void {
  const words = progressText(progress);
  if (progress.code !== stepSaid && words) say(words);
  stepSaid = progress.code;
  emit("progressed");
}

function onEnded(job: Job): void {
  say(outcome(job));
  movedOn();
}

/** Its job is no longer the reader's to follow: the document says how the extraction stands. */
function onGone(): void {
  lost.value = followed.value;
  started.value = null;
  movedOn();
}

function resume(): Promise<void> {
  return launch(() => startExtraction(props.document.id), t("documents.page.resumeFailed"));
}

/** The import of the document's plan started again, into the same document (backend mem-import). */
function restart(): Promise<void> {
  const { document: imported } = props;
  if (!imported.mem) return Promise.resolve();
  const plan = { plan_iri: imported.mem.plan_iri, conversion_id: imported.conversion_id };
  return launch(async () => (await startMemImport(imported.source_id, plan)).job, t("mem.job.restartFailed"));
}

async function launch(start: () => Promise<Job>, failed: string): Promise<void> {
  if (starting.value) return; // the button stays focusable while busy, so it can be pressed again
  starting.value = true;
  startFailure.value = null;
  startLost = false;
  try {
    const job = await start();
    started.value = job.id;
    startedKind.value = job.kind;
    say(startedWords(job.kind));
    // the button went with the state it belonged to: the keyboard goes to the section's heading,
    // where it was left on nothing
    await nextTick();
    if (focusIsFree()) heading.value?.focus();
  } catch (error) {
    startFailure.value = startNotice(error, failed, t("states.startUnknown"));
    startLost = isLost(error);
    // the import was started meanwhile, or wrote the tree; or a job may run: the document says how it stands now
    if (startLost || (error instanceof ApiError && error.code === "mem_plan_taken")) movedOn();
  } finally {
    starting.value = false;
  }
}

/** Asks after the document until its extraction's state moves on; then the page reads it again. */
function follow(): JobWatch {
  const was = latest.value?.status;
  return askWithBackoff(async (wanted) => {
    try {
      const found = await getDocument(props.document.id);
      if (!wanted()) return false;
      if (found.extraction?.status === was) return true;
      const now = found.extraction?.status;
      if (now && hasEnded(now)) say(stateLine(now));
      movedOn();
      return false;
    } catch (error) {
      if (!wanted()) return false;
      if (mayAskAgain(error)) return true; // the next question follows
      movedOn(); // gone or refused meanwhile: the page shows why
      return false;
    }
  });
}

// asked after anew for each reading of the document while no job is followed: one that came
// back as it was, or after a refusal, is asked after again
watch(
  () => (unfollowed.value ? props.document : null),
  (reading) => {
    asking?.stop();
    asking = reading ? follow() : null;
  },
  { immediate: true },
);

watch(
  () => props.document,
  async () => {
    started.value = null; // the document names its latest job now
    if (open.value && latest.value) {
      startFailure.value = null; // else said again once that job has ended
      if (startLost) say(stateLine(latest.value.status));
    }
    startLost = false;
    if (!focusWasHere) return;
    focusWasHere = false;
    await nextTick();
    if (focusIsFree()) heading.value?.focus();
  },
);

onMounted(async () => {
  if (!props.led) return;
  await nextTick(); // the region is in the page: a change of its text is heard
  say(t("documents.page.ledToRunning"));
});

onUnmounted(() => asking?.stop());
</script>

<template>
  <section ref="section" aria-labelledby="document-extraction">
    <!-- tabindex -1: where the keyboard goes once what it pressed went with its state -->
    <h2 id="document-extraction" ref="heading" tabindex="-1">
      {{ document.mem ? t("mem.job.heading") : t("documents.page.extraction") }}
    </h2>
    <p v-if="led" class="extraction__note" data-test="extraction-led">{{ t("documents.page.ledToRunning") }}</p>
    <JobProgress
      v-if="followed"
      :key="followed"
      :job-id="followed"
      :label="label"
      quiet
      @ended="onEnded"
      @gone="onGone"
      @progress="onProgress"
    />
    <template v-else>
      <p v-if="lastLine" class="extraction__note" data-test="extraction-last">{{ lastLine }}</p>
      <p v-if="unfollowed" class="extraction__note">
        {{ document.mem ? t("mem.job.following") : t("documents.page.following") }}
      </p>
      <p v-else-if="document.frozen_at" class="extraction__note">{{ t("documents.page.frozenNoExtraction") }}</p>
      <p v-else-if="document.copy_of" class="extraction__note">{{ t("documents.page.copyNoExtraction") }}</p>
      <p v-else-if="document.mem && imported" class="extraction__note">{{ t("mem.job.imported") }}</p>
      <div v-else-if="document.mem && isEditor()" class="extraction__start">
        <p v-if="startFailure" class="field__error" role="alert">
          <AppIcon name="warning" /> <NoticeText :notice="startFailure" />
        </p>
        <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
        <button
          type="button"
          class="btn primary"
          data-test="import-restart"
          :aria-disabled="starting || undefined"
          @click="restart"
        >
          {{ t("mem.job.restart") }}
        </button>
      </div>
      <p v-else-if="document.mem" class="extraction__note">{{ t("mem.job.notEditor") }}</p>
      <div v-else-if="document.own" class="extraction__start">
        <p v-if="startFailure" class="field__error" role="alert">
          <AppIcon name="warning" /> <NoticeText :notice="startFailure" />
        </p>
        <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
        <button
          type="button"
          class="btn primary"
          data-test="extraction-resume"
          :aria-disabled="starting || undefined"
          @click="resume"
        >
          {{ t("documents.page.resume") }}
        </button>
      </div>
      <p v-else class="extraction__note">{{ t("documents.page.notOwn") }}</p>
    </template>
    <!-- always in the page, so a screen reader hears each change of its text -->
    <p class="visually-hidden" role="status" data-test="extraction-status">{{ status }}</p>
  </section>
</template>

<style scoped>
.extraction__note {
  max-width: var(--reading-width);
  color: var(--text-muted);
  margin: 0 0 var(--space-2);
}

.extraction__start {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-1);
}
</style>
