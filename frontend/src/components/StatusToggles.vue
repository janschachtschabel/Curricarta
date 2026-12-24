<script setup lang="ts">
/**
 * The review statuses as toggles in a group named for what they are of (ReviewToggles, plan M1 9.8; a document's
 * interpretation, plan M3b H1): the one it stands at pressed and ticked, not by colour alone. Which one is chosen is
 * told; setting it, and saying why it failed (`problem`, shown here, where it was asked), is the caller's.
 */
import { useId } from "vue";

import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import type { Notice } from "@/notice";
import { REVIEW_STATUSES, statusIri, statusWord, type ReviewStatus } from "@/reviewStatus";

withDefaults(
  defineProps<{
    label: string;
    current: ReviewStatus | null;
    busy: boolean;
    problem: Notice | null;
    /** Those offered, where it is not all of them. */
    offered?: readonly ReviewStatus[];
  }>(),
  { offered: () => REVIEW_STATUSES },
);
defineEmits<{ choose: [status: ReviewStatus] }>();

const labelId = useId();
</script>

<template>
  <div class="review-toggles" role="group" :aria-labelledby="labelId">
    <span :id="labelId" class="review-toggles__label">{{ label }}</span>
    <!-- aria-disabled, not disabled: a toggle keeps the keyboard while the status is set -->
    <button
      v-for="status in offered"
      :key="status"
      type="button"
      class="btn btn-sm secondary"
      :aria-pressed="current === status ? 'true' : 'false'"
      :aria-disabled="busy || undefined"
      @click="$emit('choose', status)"
    >
      <!-- its room kept while off, so the row of toggles does not shift -->
      <span class="review-toggles__tick" aria-hidden="true"><AppIcon v-if="current === status" name="check" /></span>
      {{ statusWord(statusIri(status)) }}
    </button>
    <p v-if="problem" class="field__error review-toggles__problem" role="alert">
      <AppIcon name="warning" /> <NoticeText :notice="problem" />
    </p>
  </div>
</template>

<style scoped>
.review-toggles {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
}

.review-toggles__label {
  font-weight: 600;
}

.review-toggles__tick {
  display: inline-flex;
  inline-size: 1em;
}

.review-toggles__problem {
  flex-basis: 100%;
  margin: 0;
}
</style>
