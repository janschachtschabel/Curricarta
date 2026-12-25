<script setup lang="ts">
/**
 * A batch of sources on one page (plan M4v B5): how it stands, what it costs and the consent to that, its end before
 * its time, and each of its sources. Read again while it works (batchPage.ts); what its account does with it is
 * batchActions.ts. An admin sees every batch and may cancel it; the costs are the account's to release that pays.
 */
import { computed, nextTick, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { useBatchActions } from "@/batchActions";
import { cancelText, isOver } from "@/batchCosts";
import { useBatchPage } from "@/batchPage";
import AppIcon from "@/components/AppIcon.vue";
import BatchRelease from "@/components/BatchRelease.vue";
import BatchSources from "@/components/BatchSources.vue";
import BatchStanding from "@/components/BatchStanding.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import PartialState from "@/components/PartialState.vue";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { pageTitle } from "@/pageTitle";
import { useStrayPress } from "@/strayPress";

const props = defineProps<{ id: string }>();

const standing = ref<InstanceType<typeof BatchStanding> | null>(null);
const page = useBatchPage(props.id);
const { batch, loading, turning, failure, status, asked, read, see } = page;
const { busy, problem, unknown, leastCap, goOn, release, retry, cancel } = useBatchActions(page, () => standing.value?.heading ?? null);

const mayRetry = computed(
  () => batch.value !== null && batch.value.mine && batch.value.counts.failed > 0 && ["ready", "held", "done"].includes(batch.value.state) && !unknown.value,
);
const mayCancel = computed(() => batch.value !== null && !isOver(batch.value));
const cancelQuestion = computed(() => (batch.value ? [cancelText(batch.value), t("batches.page.cancelMessage")].join(" ") : ""));
const asking = ref(false);
const { replaced, stray } = useStrayPress();

watch(batch, (now) => {
  if (now) document.title = pageTitle(now.title);
  if (!mayCancel.value && asking.value) void closeQuestion();
});
// a button that came in another's place
watch([mayRetry, mayCancel, () => batch.value?.proposal === null], replaced);

/** The batch came to its end while the question stood: the button that asked it is gone as well. */
async function closeQuestion(): Promise<void> {
  asking.value = false;
  await nextTick();
  if (focusIsFree()) standing.value?.heading?.focus();
}

function pressRetry(event: MouseEvent): void {
  if (!stray(event)) void retry();
}

function askCancel(event: MouseEvent): void {
  if (busy.value || stray(event)) return;
  replaced();
  asking.value = true;
  void read(); // what is spent and held changes from moment to moment
}

/** The answer to the question; none for a moment, the dialog having come over the button pressed. */
function answer(yes: boolean): void {
  if (stray()) return;
  asking.value = false;
  if (yes) void cancel();
}

async function reload(): Promise<void> {
  goOn();
  await readAgain();
}

/** Asked for by a button that may go with what it stood beside; heard to have worked, though nothing changed. */
async function readAgain(): Promise<void> {
  const heard = status.value;
  await read();
  if (batch.value && !failure.value && status.value === heard) page.say(t("batches.page.readAnew"));
  await nextTick();
  if (focusIsFree()) standing.value?.heading?.focus();
}
</script>

<template>
  <div class="page batch">
    <RouterLink class="back-link" :to="{ name: 'batches' }">{{ t("batches.page.back") }}</RouterLink>
    <LoadingState v-if="loading && !batch" />
    <template v-else-if="!batch">
      <h1>{{ t("app.titles.batch") }}</h1>
      <ErrorState
        v-if="failure"
        :message="failure.text"
        :reason="failure.reason"
        :explanation="failure.explanation"
        @retry="readAgain"
      />
    </template>
    <template v-else>
      <h1><bdi>{{ batch.title }}</bdi></h1>
      <BatchStanding ref="standing" :batch="batch" />
      <div v-if="problem" class="batch__problem">
        <p class="field__error" role="alert" data-test="batch-problem"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
        <button v-if="unknown" type="button" class="btn secondary" data-test="read-again" @click="readAgain">
          {{ t("batches.page.readAgain") }}
        </button>
      </div>
      <BatchRelease :batch="batch" :busy="busy" :unknown="unknown" :least-cap="leastCap" @release="release" @reload="reload" @typed="goOn" />
      <div v-if="mayRetry || mayCancel" class="batch__ways">
        <div v-if="mayRetry" class="batch__way">
          <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
          <button type="button" class="btn secondary" data-test="retry" aria-describedby="batch-retry-hint" :aria-disabled="busy || undefined" @click="pressRetry">
            {{ t("batches.page.retry", { count: batch.counts.failed }) }}
          </button>
          <p id="batch-retry-hint" class="field__hint">{{ t("batches.page.retryHint") }}</p>
        </div>
        <div v-if="mayCancel" class="batch__way">
          <button type="button" class="btn secondary" data-test="cancel-batch" aria-describedby="batch-cancel-hint" :aria-disabled="busy || undefined" @click="askCancel">
            {{ t("batches.page.cancel") }}
          </button>
          <p id="batch-cancel-hint" class="field__hint">{{ cancelText(batch) }}</p>
        </div>
      </div>
      <BatchSources :batch="batch" :seen="asked" :turning="turning" @see="see" />
      <ConfirmDialog
        v-if="asking"
        :title="t('batches.page.cancelTitle')"
        :message="cancelQuestion"
        :confirm-label="t('batches.page.cancel')"
        :cancel-label="t('batches.page.cancelNot')"
        @confirm="answer(true)"
        @cancel="answer(false)"
      />
    </template>
    <!-- always in the page, so their first words are read out -->
    <PartialState class="batch__partial" :notice="batch ? failure : null" :retry="failure !== null" @retry="readAgain" />
    <p class="visually-hidden" role="status" data-test="batch-status">{{ status }}</p>
  </div>
</template>

<style scoped>
.batch h1 {
  overflow-wrap: anywhere;
}

.batch__problem {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  margin-block-end: var(--space-3);
}

.batch__ways {
  display: grid;
  gap: var(--space-2);
  margin-block-end: var(--space-4);
}

.batch__way {
  display: grid;
  gap: var(--space-0);
  justify-items: start;
}

.batch__way p {
  margin: 0;
}

/* Room only once it says something; empty, it waits in the page without a gap. */
.batch__partial:not(:empty) {
  margin-block-start: var(--space-2);
}
</style>
