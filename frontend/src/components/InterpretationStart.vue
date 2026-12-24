<script setup lang="ts">
/**
 * The start of a document's interpretation (plan M3b H1; DocumentInterpretation): offered to the document's owner,
 * going on where the last one stopped. Where none is possible - locked on this server, not checked yet, an import,
 * another's document -, or nothing is left to do, one sentence says so, without a button. The step a start gave back is told, and a refusal for
 * how the document stands by now, so that the section reads it again.
 */
import { computed, ref } from "vue";

import { ApiError, startInterpretation, type Interpretation, type Job, type Run } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import { t } from "@/i18n/de";
import { dueCount, mayWait } from "@/interpretationWords";
import { failureNotice, type Notice } from "@/notice";

const props = defineProps<{
  documentId: string;
  own: boolean;
  found: Interpretation;
  /** It was started before. */
  begun: boolean;
  /** The runs of the document's stages: whether it was checked anew since. */
  runs: Run[];
}>();
const emit = defineEmits<{ started: [job: Job]; refused: [] }>();

const due = computed(() => dueCount(props.found) > 0);
const starting = ref(false);
const failure = ref<Notice | null>(null);

async function start(): Promise<void> {
  if (starting.value) return; // the button stays focusable while busy, so it can be pressed again
  starting.value = true;
  failure.value = null;
  try {
    emit("started", await startInterpretation(props.documentId));
  } catch (error) {
    failure.value = failureNotice(error, t("interpretation.startFailed"));
    if (error instanceof ApiError && error.status === 409) emit("refused");
  } finally {
    starting.value = false;
  }
}
</script>

<template>
  <p v-if="found.closed" class="interpretation-start__note" data-test="interpretation-closed">{{ t(`refusals.${found.closed}`) }}</p>
  <p v-else-if="!own" class="interpretation-start__note">{{ t("interpretation.notOwn") }}</p>
  <p v-else-if="!due && !mayWait(found, runs)" class="interpretation-start__note">{{ t("interpretation.nothingLeft") }}</p>
  <div v-else class="interpretation-start">
    <p v-if="begun && !due" class="interpretation-start__note">{{ t("interpretation.nothingDue") }}</p>
    <p v-if="failure" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="failure" /></p>
    <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
    <button type="button" class="btn primary" data-test="interpretation-start" :aria-disabled="starting || undefined" @click="start">
      {{ begun ? t("interpretation.resume") : t("interpretation.start") }}
    </button>
  </div>
</template>

<style scoped>
.interpretation-start {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-1);
}

.interpretation-start__note {
  max-width: var(--reading-width);
  color: var(--text-muted);
  margin: 0;
}
</style>
