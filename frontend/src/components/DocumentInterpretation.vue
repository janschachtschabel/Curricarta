<script setup lang="ts">
/**
 * A document's interpretation, on its page (plan M3b H1; backend app/api/interpretation.py): what it is, how the
 * statements stand (InterpretationCounts), the step of its chain that waits or runs, and its start
 * (InterpretationStart). What was read of each row is reviewed in the tree (RowInterpretation).
 *
 * A step is followed and cancelled by who may (JobProgress); another reads how it stands, asked after as a job is
 * (jobWatch.ts). One that waits long may wait for a worker nobody started: that is said. Ended, the state is read
 * again: the next step was made before, and is followed in turn, until none
 * is open. What changes is said once in a region of the section's own. What the keyboard rested on in the
 * section goes with the state it belonged to: it then goes to the section's heading.
 */
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";

import { getInterpretation, type CurriculumDocument, type Interpretation, type InterpretationStep, type Job } from "@/api";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import InterpretationCounts from "@/components/InterpretationCounts.vue";
import InterpretationStart from "@/components/InterpretationStart.vue";
import JobProgress from "@/components/JobProgress.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { finishedWords, stepWord } from "@/interpretationWords";
import { jobFailureText } from "@/jobMessages";
import { askWithBackoff, hasEnded, mayAskAgain, type JobWatch } from "@/jobWatch";
import { sayAnew } from "@/liveRegion";
import { useSectionReading } from "@/sectionReading";

const LONG_WAIT_MS = 5 * 60_000;

const props = defineProps<{ document: CurriculumDocument; refresh: number }>();
/** A step of the chain ended: what it made besides, such as an occupation proposed, may be there now. */
const emit = defineEmits<{ ended: [] }>();

const section = ref<HTMLElement | null>(null);
const heading = ref<HTMLElement | null>(null);
const { shown, failure, hidden, load, retry } = useSectionReading<Interpretation>(
  () => getInterpretation(props.document.id),
  t("interpretation.loadFailed"),
  heading,
);
/** The step a start gave back, followed until the state is read again. */
const started = ref<Job | null>(null);
/** The job that is no longer the reader's to follow: its state is asked after instead. */
const lost = ref<string | null>(null);
/** The job followed, as it last answered, and when the page last heard of the step. */
const heard = ref<Job | null>(null);
const now = ref(Date.now());
const status = ref("");
let asking: JobWatch | null = null;

const step = computed(() => shown.value?.step ?? null);
const open = computed(() => step.value !== null && !hasEnded(step.value.status));
const followed = computed(() => {
  if (started.value) return { id: started.value.id, kind: started.value.kind };
  const id = step.value?.job_id;
  return open.value && step.value && id && id !== lost.value ? { id, kind: step.value.kind } : null;
});
const unfollowed = computed(() => open.value && followed.value === null);
/** Asked after while the last reading came: one that did not is said, with its retry. */
const asked = computed(() => unfollowed.value && failure.value === null);
const waitsLong = computed(() => {
  const job = heard.value?.id === followed.value?.id ? heard.value : null;
  const waiting = job ?? started.value ?? step.value;
  // one handed back waits for its next try: since when it was made says nothing of how long
  if (waiting?.status !== "queued" || (job?.attempts ?? 0) > 0) return false;
  return now.value - Date.parse(waiting.created_at) >= LONG_WAIT_MS;
});
const begun = computed(() => step.value !== null || (shown.value?.statements.decomposed ?? 0) > 0);
const stepLine = computed(() => step.value && stateLine(step.value));
/** How it ended: the last step's name says something only where that failed or was cancelled. */
const endLine = computed(() => {
  if (!shown.value || !step.value || open.value) return null;
  return step.value.status === "done" ? finishedWords(shown.value) : t("interpretation.last", { line: stateLine(step.value) });
});

function stateLine({ kind, status: now, error_code }: Pick<Job, "kind" | "status" | "error_code">): string {
  const line = t("interpretation.stepState", { step: stepWord(kind), status: t(`jobs.status.${now}`) });
  return now === "failed" ? `${line}. ${jobFailureText(error_code)}` : line;
}

function say(words: string): void {
  status.value = sayAnew(status.value, words);
}

/** Reads the state again; the keyboard, where it was in the section, stays there once what it rested on went. */
async function loadAnew(): Promise<void> {
  const wasHere = section.value?.contains(document.activeElement) ?? false;
  await load();
  await nextTick();
  if (wasHere && focusIsFree()) heading.value?.focus();
}

/** How a step ended, with the one that follows it where the state was read again. */
function sayEnded(ended: string): void {
  if (failure.value || !step.value) return say(ended);
  const next = t("interpretation.stepNext", { ended, step: stepWord(step.value.kind) });
  say(open.value ? next : step.value.status === "done" ? finishedWords(shown.value!) : ended);
}

async function onEnded(job: Job): Promise<void> {
  await loadAnew();
  sayEnded(stateLine(job));
}

function onState(job: Job): void {
  heard.value = job;
  now.value = Date.now();
}

async function onGone(): Promise<void> {
  lost.value = followed.value?.id ?? null;
  started.value = null;
  await loadAnew();
}

async function onStarted(job: Job): Promise<void> {
  started.value = job;
  say(t("interpretation.started"));
  await loadAnew();
}

/** No answer came to a start: a step that runs is shown and said, else what the start says of it stays. */
async function onLost(): Promise<void> {
  await loadAnew();
  if (open.value && stepLine.value) say(stepLine.value);
}

/** Asks how the interpretation stands until no step is open. */
function follow(): JobWatch {
  return askWithBackoff(async (wanted) => {
    try {
      const was = step.value;
      const found = await getInterpretation(props.document.id);
      if (!wanted()) return false;
      shown.value = found;
      const now = found.step;
      if (now && (now.status !== was?.status || now.kind !== was.kind)) say(now.status === "done" ? finishedWords(found) : stateLine(now));
    } catch (error) {
      if (!wanted()) return false;
      if (!mayAskAgain(error)) await load(); // gone or refused meanwhile: the section shows why
    }
    return asked.value;
  });
}

watch(asked, (now) => {
  asking?.stop();
  asking = now ? follow() : null;
});
watch(
  shown,
  () => {
    started.value = null;
    now.value = Date.now();
  },
  { flush: "sync" },
);
/** Whether a step ended between two readings: the one there is, or the one before it. */
function anyEnded(was: InterpretationStep | null, now: InterpretationStep | null): boolean {
  if (!now) return false;
  const same = was?.kind === now.kind && was.created_at === now.created_at;
  return same ? !hasEnded(was.status) && hasEnded(now.status) : hasEnded(now.status) || (was !== null && !hasEnded(was.status));
}
watch(shown, (now, was) => {
  if (now && was && anyEnded(was.step, now.step)) emit("ended");
});
watch(() => props.refresh, load);
onMounted(load);
onUnmounted(() => asking?.stop());
</script>

<template>
  <section ref="section" aria-labelledby="document-interpretation">
    <!-- tabindex -1: where the keyboard goes once what it pressed went with its state -->
    <h2 id="document-interpretation" ref="heading" tabindex="-1">{{ t("interpretation.heading") }}</h2>
    <p class="interpretation__note">{{ t("interpretation.intro") }}</p>
    <template v-if="!shown">
      <!-- no retry: none changes whose content it is -->
      <EmptyState v-if="hidden" :level="3" :title="t('conversionPage.hiddenTitle')" :body="t('refusals.file_hidden')" />
      <ErrorState
        v-else-if="failure"
        :message="failure.text"
        :reason="failure.reason"
        :explanation="failure.explanation"
        @retry="retry()"
      />
      <LoadingState v-else :label="t('interpretation.loading')" />
    </template>
    <template v-else>
      <template v-if="followed">
        <JobProgress :key="followed.id" :job-id="followed.id" :label="stepWord(followed.kind)" quiet @ended="onEnded" @gone="onGone" @state="onState" />
        <p class="interpretation__note">{{ t("interpretation.chain") }}</p>
      </template>
      <template v-else-if="unfollowed">
        <p data-test="interpretation-step">{{ stepLine }}</p>
        <p v-if="asked" class="interpretation__note">{{ t("interpretation.following") }}</p>
      </template>
      <p v-else-if="endLine" class="interpretation__note">{{ endLine }}</p>
      <p v-else-if="!begun" class="interpretation__note">{{ t("interpretation.none") }}</p>
      <p v-if="waitsLong" class="interpretation__note">{{ t("interpretation.waitsLong") }}</p>
      <InterpretationCounts :found="shown" :document-id="document.id" />
      <InterpretationStart
        v-if="!hidden && !open && !followed"
        :document-id="document.id"
        :own="document.own"
        :found="shown"
        :begun="begun"
        @started="onStarted"
        @refused="loadAnew"
        @lost="onLost"
      />
    </template>
    <!-- both in the page from the start, so a screen reader hears each change of their text -->
    <PartialState :notice="shown ? failure : null" :retry="!hidden" @retry="retry()" />
    <p class="visually-hidden" role="status" data-test="interpretation-status">{{ status }}</p>
  </section>
</template>

<style scoped>
.interpretation__note {
  max-width: var(--reading-width);
  color: var(--text-muted);
  margin: 0 0 var(--space-2);
}
</style>
