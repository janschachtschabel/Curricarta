<script setup lang="ts">
/**
 * The file of a listed entry - a seed's candidate - fetched on an editor's word (backend app/api/source_fetch.py),
 * on the entry's page: the start, how far the fetch is, why the last one failed, and from when on the host may be
 * asked again where it asked to wait. What happens while the reader is here is announced in a region that is there
 * from the start; a state found on arrival is shown, not announced. The section stays when the file has come
 * (`fetch` null): it says so, and holds the keyboard that rested on its button or its job.
 *
 * The fetch may be another editor's, whose job answers this one 404 (app/api/jobs.py): then the entry itself is asked
 * after until the fetch has ended. How a fetch ended is read at the entry in any case - it says more than the job.
 */
import { computed, nextTick, onUnmounted, ref, watch } from "vue";

import { ApiError, getSource, startFetch, type SourceDetail, type SourceFetch } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import JobProgress from "@/components/JobProgress.vue";
import NoticeText from "@/components/NoticeText.vue";
import { isLost } from "@/conceptRefusals";
import { focusIsFree } from "@/focusRescue";
import { momentFormat, t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";
import { askWithBackoff, mayAskAgain, type JobWatch } from "@/jobWatch";
import { sayAnew } from "@/liveRegion";
import type { Notice } from "@/notice";
import { startNotice } from "@/startNotice";

/** `fetch`: how the entry's fetch stands, as the entry says it; null once it has its file. */
const props = defineProps<{ sourceId: string; fetch: SourceFetch | null }>();
// read: the entry as the server has it now, for the page to show; unreadable: it could not be read - the page says why
const emit = defineEmits<{ read: [source: SourceDetail]; unreadable: [] }>();

const job = ref<string | null>(props.fetch?.job_id ?? null);
/** The job that answered it is gone: another editor's. */
const lostJob = ref<string | null>(null);
const busy = ref(false);
const refusal = ref<Notice | null>(null);
const status = ref("");
const section = ref<HTMLElement | null>(null);
const heading = ref<HTMLElement | null>(null);
let asking: JobWatch | null = null;
let left = false;

const restsText = computed(() => restsOf(props.fetch));
const failureText = computed(() => failureOf(props.fetch));

function restsOf(state: SourceFetch | null): string {
  const until = state?.rests_until;
  return until ? t("entryPage.fetch.restsUntil", { moment: momentFormat.format(new Date(until)) }) : "";
}

function failureOf(state: SourceFetch | null): string {
  return state?.error_code ? `${t("entryPage.fetch.failed")} ${whyText(state.error_code)}` : "";
}

/** Why, in a candidate's own words where the general ones have the reader take another address: this one stays. */
function whyText(code: string): string {
  switch (code) {
    case "url_not_allowed":
    case "unsupported_type":
    case "too_many_redirects":
      return t(`entryPage.fetch.failures.${code}`);
    default:
      return jobFailureText(code);
  }
}

watch(
  () => props.fetch,
  (now) => {
    job.value = now?.job_id ?? null;
  },
);

function say(message: string): void {
  if (message) status.value = sayAnew(status.value, message);
}

/** How the fetch that has ended went, as the entry says it. */
function outcome(found: SourceDetail): string {
  if (!found.fetch) return t("entryPage.fetch.done");
  if (!found.fetch.error_code) return t("entryPage.fetch.stopped");
  return `${failureOf(found.fetch)} ${restsOf(found.fetch)}`.trim();
}

/** The section's state changes under the keyboard: what it rested on may go, and then the heading takes it. */
async function show(found: SourceDetail): Promise<void> {
  const active = document.activeElement;
  const inside = section.value?.contains(active) ?? false;
  emit("read", found);
  await nextTick();
  if (inside && (focusIsFree() || !active?.isConnected)) heading.value?.focus();
}

/** Reads the entry; says how its fetch ended, or answers true where it has not yet, or no answer came: ask again. */
async function readEnded(wanted: () => boolean): Promise<boolean> {
  try {
    const found = await getSource(props.sourceId);
    if (!wanted() || left) return false;
    if (found.fetch?.job_id) return true;
    await show(found);
    say(outcome(found));
  } catch (error) {
    if (!wanted() || left) return false;
    if (mayAskAgain(error)) return true;
    emit("unreadable");
  }
  return false;
}

function follow(): void {
  asking?.stop();
  asking = askWithBackoff(readEnded);
}

/** The job this page follows has ended: the entry says how. */
async function ended(): Promise<void> {
  if (await readEnded(() => true)) follow();
}

function gone(): void {
  lostJob.value = job.value;
  follow();
}

async function start(): Promise<void> {
  if (busy.value) return; // the button stays focusable while busy, so it can be pressed again
  const from = document.activeElement;
  busy.value = true;
  refusal.value = null;
  try {
    const started = await startFetch(props.sourceId);
    if (left) return;
    job.value = started.id;
    say(t("entryPage.fetch.started"));
    await nextTick();
    // the button went with the state it belonged to
    if (document.activeElement === from || focusIsFree()) heading.value?.focus();
  } catch (error) {
    refusal.value = startNotice(error, t("entryPage.fetch.notStarted"), t("states.startUnknown"));
    // no answer: it may have started; a conflict: the entry has changed since it was read
    if (isLost(error) || (error instanceof ApiError && error.status === 409)) void lookAgain();
  } finally {
    busy.value = false;
  }
}

/** After a start that did not go through: what the entry says now. Where that fails too, what was said stays. */
async function lookAgain(): Promise<void> {
  const found = await getSource(props.sourceId).catch(() => null);
  if (!found || left) return;
  const started = Boolean(found.fetch?.job_id);
  if (started || !found.fetch) refusal.value = null;
  await show(found);
  if (started) say(t("entryPage.fetch.started"));
  else if (!found.fetch) say(outcome(found));
}

onUnmounted(() => {
  left = true;
  asking?.stop();
});
</script>

<template>
  <section ref="section" class="fetch" aria-labelledby="source-fetch">
    <!-- tabindex -1: where the keyboard goes once the button it pressed went with its state -->
    <h2 id="source-fetch" ref="heading" tabindex="-1">{{ t("entryPage.fetch.heading") }}</h2>
    <template v-if="job">
      <JobProgress
        v-if="job !== lostJob"
        :key="job"
        :job-id="job"
        :label="t('entryPage.fetch.jobLabel')"
        quiet
        @ended="ended"
        @gone="gone"
      />
      <p v-else class="fetch__note" data-test="fetch-following">{{ t("entryPage.fetch.following") }}</p>
    </template>
    <p v-else-if="!fetch" class="fetch__note" data-test="fetch-done">{{ t("entryPage.fetch.done") }}</p>
    <template v-else>
      <p class="fetch__note">{{ t("entryPage.fetch.intro") }}</p>
      <p v-if="failureText" class="fetch__failure" data-test="fetch-failure">
        <AppIcon name="warning" /> <span>{{ failureText }}</span>
      </p>
      <p v-if="restsText" class="fetch__note" data-test="fetch-rests">{{ restsText }}</p>
      <p v-if="refusal" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="refusal" /></p>
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button type="button" class="btn primary" data-test="fetch-start" :aria-disabled="busy || undefined" @click="start">
        {{ t("entryPage.fetch.start") }}
      </button>
    </template>
    <!-- always in the page, so a screen reader hears each change of its text -->
    <p class="visually-hidden" role="status" data-test="fetch-status">{{ status }}</p>
  </section>
</template>

<style scoped>
.fetch__note {
  max-width: var(--reading-width);
  color: var(--text-muted);
  margin: 0 0 var(--space-2);
}

/* Words and the sign together: the colour is the second signal, not the only one (SC 1.4.1). */
.fetch__failure {
  display: flex;
  gap: var(--space-1);
  max-width: var(--reading-width);
  margin: 0 0 var(--space-2);
  color: var(--danger);
}
</style>
