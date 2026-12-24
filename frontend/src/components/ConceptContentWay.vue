<script setup lang="ts">
/**
 * Why a competency cannot be confirmed yet (plan M3b H2; ConceptGroupItem.vue): its content is open or turned down;
 * and the way there, in place of a button that would be refused.
 */
import { useId } from "vue";

import { t } from "@/i18n/de";

defineProps<{ rejected: boolean; /** The id of the competency's heading. */ heading: string; busy: boolean }>();
defineEmits<{ go: [] }>();

const id = useId();
</script>

<template>
  <div class="page-notice page-notice__row">
    <p class="page-notice__text">{{ rejected ? t("conceptReview.item.contentRejected") : t("conceptReview.item.contentOpen") }}</p>
    <button :id="id" type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" :aria-labelledby="`${id} ${heading}`" @click="$emit('go')">
      {{ rejected ? t("conceptReview.item.reopenContent") : t("conceptReview.item.toContent") }}
    </button>
  </div>
</template>
