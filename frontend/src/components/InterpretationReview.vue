<script setup lang="ts">
/**
 * The review status of one decomposition or one link of an interpretation, to set (plan M3b H1; rowInterpretation.ts):
 * the toggles of the tree's rows (StatusToggles), named by what they are of. One read from another wording is not
 * confirmed as it is: it is turned down, or taken back to proposed, so that a run may replace it. Nor is a link to a
 * concept the editors rejected.
 */
import { computed, ref } from "vue";

import type { ConceptLink, Decomposition, InterpretationItem } from "@/api";
import StatusToggles from "@/components/StatusToggles.vue";
import { t } from "@/i18n/de";
import { quoted } from "@/interpretationWords";
import type { Notice } from "@/notice";
import { REVIEW_STATUSES, statusOf, type ReviewStatus } from "@/reviewStatus";
import type { RowActs } from "@/rowInterpretation";

const props = defineProps<{
  kind: InterpretationItem["kind"];
  row: Decomposition | ConceptLink;
  /** What it is, in words. */
  name: string;
  /** The action a concept stands at, where the page shows several. */
  at?: string;
  acts: RowActs;
  /** Read from another wording, or of a concept rejected: no confirming it. */
  outdated?: boolean;
}>();

const busy = ref(false);
const problem = ref<Notice | null>(null);
const current = computed(() => statusOf(props.row.review_status));
const offered = computed(() =>
  props.outdated ? REVIEW_STATUSES.filter((status) => status !== "confirmed" || status === current.value) : REVIEW_STATUSES,
);

async function choose(status: ReviewStatus): Promise<void> {
  if (busy.value || status === current.value) return;
  busy.value = true;
  problem.value = null;
  const { id, revision } = props.row;
  problem.value = await props.acts.review({ kind: props.kind, id, revision }, status, quoted(props.name, props.at));
  busy.value = false;
}
</script>

<template>
  <StatusToggles
    :label="t('interpretation.row.review', { what: quoted(name, at) })"
    :current="current"
    :busy="busy"
    :problem="problem"
    :offered="offered"
    @choose="choose"
  />
</template>
