<script setup lang="ts">
/**
 * Why a decision on a concept did not go through (plan M3b H2; conceptRefusals.ts), said anew each time; where it is
 * not known whether it did, the button that looks again.
 */
import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import type { Refused } from "@/conceptRefusals";
import { t } from "@/i18n/de";

defineProps<{ refused: Refused; /** Which try it is of. */ attempt: number; busy: boolean }>();
defineEmits<{ again: [] }>();
</script>

<template>
  <div class="concept-refusal">
    <p :key="attempt" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="refused.notice" /></p>
    <button v-if="refused.again" type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" @click="!busy && $emit('again')">
      {{ t("conceptReview.failed.lookAgain") }}
    </button>
  </div>
</template>

<style scoped>
.concept-refusal {
  min-inline-size: 0;
}

.concept-refusal p {
  margin: 0;
  overflow-wrap: anywhere;
}
</style>
