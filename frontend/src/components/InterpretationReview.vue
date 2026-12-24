<script setup lang="ts">
/**
 * The review status of one decomposition or one link of an interpretation, to set (plan M3b H1; rowInterpretation.ts):
 * the toggles of the tree's rows (StatusToggles), named by what they are of. One read from another wording is only
 * taken back to proposed, so that a run may replace it.
 */
import { computed, ref } from "vue";

import type { ConceptLink, Decomposition, InterpretationItem } from "@/api";
import StatusToggles from "@/components/StatusToggles.vue";
import { isolate } from "@/bidi";
import { t } from "@/i18n/de";
import type { Notice } from "@/notice";
import { REVIEW_STATUSES, statusOf, type ReviewStatus } from "@/reviewStatus";
import type { RowActs } from "@/rowInterpretation";

const props = defineProps<{
  kind: InterpretationItem["kind"];
  row: Decomposition | ConceptLink;
  /** What it is, in words. */
  name: string;
  acts: RowActs;
  /** Only the way back is offered. */
  resetOnly?: boolean;
}>();

const busy = ref(false);
const problem = ref<Notice | null>(null);
const current = computed(() => statusOf(props.row.review_status));
const offered = computed(() =>
  props.resetOnly ? REVIEW_STATUSES.filter((status) => status === "proposed" || status === current.value) : REVIEW_STATUSES,
);

async function choose(status: ReviewStatus): Promise<void> {
  if (busy.value || status === current.value) return;
  busy.value = true;
  problem.value = null;
  const { id, revision } = props.row;
  problem.value = await props.acts.review({ kind: props.kind, id, revision }, status, props.name);
  busy.value = false;
}
</script>

<template>
  <StatusToggles
    v-if="!resetOnly || current !== 'proposed'"
    :label="t('interpretation.row.review', { name: isolate(name) })"
    :current="current"
    :busy="busy"
    :problem="problem"
    :offered="offered"
    @choose="choose"
  />
</template>
