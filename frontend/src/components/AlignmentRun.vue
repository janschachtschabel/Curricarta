<script setup lang="ts">
/**
 * The run that looks entries up for the confirmed concepts (plan M3c D4; backend app/api/alignments.py): which releases
 * are loaded, the two ways to start one - by rule, free, and by the model, at the editor's cost, apart from it - and
 * how far one is. One's own is followed and cancelled as a job (JobProgress); another's by the state alone. Its end is
 * told to the page, which reads the list and the counts again and says things in its one region (`say`); also where
 * nobody saw it: another run stands in its place by then.
 */
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";

import {
  ApiError,
  getAlignmentRun,
  startAlignment,
  type AlignmentCounts,
  type AlignmentJob,
  type AlignmentRunState,
  type AuthorityRelease,
  type Job,
} from "@/api";
import { runWord } from "@/alignmentWords";
import AppIcon from "@/components/AppIcon.vue";
import ErrorState from "@/components/ErrorState.vue";
import JobProgress from "@/components/JobProgress.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import PartialState from "@/components/PartialState.vue";
import { isLost } from "@/conceptRefusals";
import { focusIsFree } from "@/focusRescue";
import { dayFormat, momentFormat, t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";
import { progressText } from "@/jobProgress";
import { askWithBackoff, hasEnded, mayAskAgain, type JobWatch } from "@/jobWatch";
import { failureNotice, type Notice } from "@/notice";
import { useSectionReading } from "@/sectionReading";

const props = defineProps<{
  /** What there is to do; null while it is not known. */
  counts: AlignmentCounts[] | null;
  countsFailure: Notice | null;
}>();
const emit = defineEmits<{ say: [words: string]; ended: []; recount: [] }>();

const section = ref<HTMLElement | null>(null);
const heading = ref<HTMLElement | null>(null);
const { shown, failure, load, retry } = useSectionReading<AlignmentRunState>(getAlignmentRun, t("alignments.run.loadFailed"), heading);
/** Which start is on its way, and why the last one was refused. */
const starting = ref<"rule" | "model" | null>(null);
const refused = ref<{ way: "rule" | "model"; notice: Notice } | null>(null);
/** The job that is no longer the reader's to follow: the state is asked after instead. */
const lost = ref<string | null>(null);
let asking: JobWatch | null = null;

const job = computed(() => shown.value?.job ?? null);
const open = computed(() => job.value !== null && !hasEnded(job.value.status));
const followed = computed(() => (open.value && job.value?.job_id !== lost.value ? (job.value?.job_id ?? null) : null));
/** Another's run is asked after, unless the last reading did not come: then its notice has the retry. */
const unfollowed = computed(() => open.value && followed.value === null && failure.value === null);
const sum = (of: "due" | "to_ask") => (props.counts ?? []).reduce((total, one) => total + one[of], 0);
const dueWords = computed(() => props.counts && t("alignments.run.due", { count: sum("due") }));
const askWords = computed(() => props.counts && t("alignments.run.toAsk", { count: sum("to_ask") }));
/** Offered too where the numbers did not come: the server refuses a start with nothing to ask. */
const modelOffered = computed(() => (props.counts ? sum("to_ask") > 0 : props.countsFailure !== null));

function stateLine({ kind, status, error_code }: Pick<AlignmentJob, "kind" | "status" | "error_code">): string {
  const line = t("alignments.run.state", { kind: runWord(kind), status: t(`jobs.status.${status}`) });
  return status === "failed" ? `${line}. ${jobFailureText(error_code)}` : line;
}

function releaseWords({ version, released_on, loaded_at }: AuthorityRelease): string {
  if (!version || !released_on || !loaded_at) return t("alignments.run.notLoaded");
  const [day, moment] = [dayFormat.format(Date.parse(released_on)), momentFormat.format(Date.parse(loaded_at))];
  return t("alignments.run.release", { version, day, moment });
}

function showJob(now: AlignmentJob): void {
  if (shown.value) shown.value = { ...shown.value, job: now };
}

/**
 * The end of the run shown as open, whichever reading brings it. Runs are told apart by when they were made: another's
 * names no job, and one is open at a time.
 */
watch(job, (now, before) => {
  if (!now || !before || hasEnded(before.status)) return;
  const replaced = now.created_at !== before.created_at;
  if (!replaced && !hasEnded(now.status)) return;
  emit("say", replaced ? t("alignments.run.replaced", { kind: runWord(before.kind), line: stateLine(now) }) : stateLine(now));
  emit("ended");
});

function onEnded({ status, error_code, finished_at }: Job): void {
  if (job.value) showJob({ ...job.value, status, error_code, finished_at });
}

async function onGone(): Promise<void> {
  lost.value = followed.value;
  await load();
}

async function start(way: "rule" | "model"): Promise<void> {
  if (starting.value) return; // the buttons stay focusable while busy, so they can be pressed again
  starting.value = way;
  refused.value = null;
  try {
    const { job: now, started } = await startAlignment(way === "model");
    showJob(now);
    emit("say", started ? t(`alignments.run.started.${way}`) : t("alignments.run.already", { kind: runWord(now.kind) }));
  } catch (error) {
    const notice = failureNotice(error, t("alignments.run.startFailed"));
    if (isLost(error)) {
      // it may be going, at the editor's cost: the state tells
      await load();
      if (open.value && job.value) emit("say", t("alignments.run.foundRunning", { kind: runWord(job.value.kind) }));
      else refused.value = { way, notice: { ...notice, text: t("alignments.run.startUnknown") } };
      return;
    }
    refused.value = { way, notice };
    if (error instanceof ApiError && error.code === "nothing_to_ask") emit("recount");
    // locked or unloaded since: the state says so in place of the buttons
    else if (error instanceof ApiError && error.status === 409) await load();
  } finally {
    starting.value = null;
  }
}

/** Asks how another's run stands until it ended. */
function follow(): JobWatch {
  return askWithBackoff(async (wanted) => {
    try {
      const found = await getAlignmentRun();
      if (!wanted()) return false;
      shown.value = found;
    } catch (error) {
      if (!wanted()) return false;
      if (!mayAskAgain(error)) await load(); // refused meanwhile: the section shows why
    }
    return unfollowed.value;
  });
}

watch(unfollowed, (now) => {
  asking?.stop();
  asking = now ? follow() : null;
});
// before the render: what the keyboard rests on may go with a start, an end or a notice; then to the heading
watch([open, followed, modelOffered, () => shown.value?.closed, () => props.countsFailure], async () => {
  const wasHere = section.value?.contains(document.activeElement) ?? false;
  await nextTick();
  if (wasHere && focusIsFree()) heading.value?.focus();
});
onMounted(load);
onUnmounted(() => asking?.stop());
</script>

<template>
  <section ref="section" class="alignment-run" aria-labelledby="alignment-run">
    <!-- tabindex -1: where the keyboard goes once what it pressed went with its state -->
    <h2 id="alignment-run" ref="heading" tabindex="-1">{{ t("alignments.run.heading") }}</h2>
    <template v-if="!shown">
      <ErrorState v-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="retry()" />
      <LoadingState v-else :label="t('alignments.run.loading')" />
    </template>
    <template v-else>
      <h3>{{ t("alignments.run.releases") }}</h3>
      <ul data-test="releases">
        <li v-for="one in shown.sources" :key="one.source">
          <strong>{{ t(`alignments.systems.${one.source}`) }}</strong>: {{ releaseWords(one) }}
        </li>
      </ul>
      <template v-if="open && job">
        <JobProgress v-if="followed" :key="followed" :job-id="followed" :label="runWord(job.kind)" quiet @ended="onEnded" @gone="onGone" />
        <template v-else>
          <p>{{ stateLine(job) }}</p>
          <p v-if="job.progress">{{ progressText(job.progress) }}</p>
          <p class="alignment-run__note">{{ t("alignments.run.following") }}</p>
        </template>
      </template>
      <template v-else>
        <p v-if="job" class="alignment-run__note">
          {{ job.finished_at ? t("alignments.run.last", { line: stateLine(job), moment: momentFormat.format(Date.parse(job.finished_at)) }) : stateLine(job) }}
        </p>
        <p v-if="shown.closed">{{ t(`refusals.${shown.closed}`) }}</p>
        <div v-else class="alignment-run__starts">
          <div data-test="start">
            <button
              type="button"
              class="btn primary"
              aria-describedby="alignment-run-rule"
              :aria-disabled="starting !== null || undefined"
              @click="start('rule')"
            >
              {{ t("alignments.run.ruleStart") }}
            </button>
            <p id="alignment-run-rule" class="alignment-run__note">
              {{ t("alignments.run.ruleHint") }} {{ dueWords }}
            </p>
            <p v-if="refused?.way === 'rule'" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="refused.notice" /></p>
          </div>
          <div data-test="start">
            <button
              v-if="modelOffered"
              type="button"
              class="btn secondary"
              aria-describedby="alignment-run-model"
              :aria-disabled="starting !== null || undefined"
              @click="start('model')"
            >
              {{ t("alignments.run.modelStart") }}
            </button>
            <p v-if="modelOffered" id="alignment-run-model" class="alignment-run__note">{{ t("alignments.run.modelHint") }} {{ askWords }}</p>
            <p v-else-if="counts" class="alignment-run__note">{{ t("alignments.run.nothingToAsk") }}</p>
            <p v-if="refused?.way === 'model'" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="refused.notice" /></p>
          </div>
        </div>
      </template>
    </template>
    <!-- both in the page from the start, so a later failure is heard -->
    <PartialState :notice="shown ? failure : null" retry @retry="retry()" />
    <PartialState :notice="shown ? countsFailure : null" retry @retry="emit('recount')" />
  </section>
</template>

<style scoped>
.alignment-run,
.alignment-run__starts,
.alignment-run__starts > div {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  min-inline-size: 0;
}

.alignment-run__starts {
  gap: var(--space-2);
}

.alignment-run h2,
.alignment-run h3,
.alignment-run p,
.alignment-run ul {
  margin: 0;
  overflow-wrap: anywhere;
}

.alignment-run__note {
  max-inline-size: var(--reading-width);
  color: var(--text-muted);
}
</style>
