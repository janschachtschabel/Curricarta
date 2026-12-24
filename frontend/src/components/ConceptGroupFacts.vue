<script setup lang="ts">
/** What is proposed (plan M3b H2; ConceptGroupItem.vue): its name and kind, a competency's operator and content, and how often. */
import { computed } from "vue";

import type { Labels, ProposalGroup } from "@/api";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";

const props = defineProps<{
  group: ProposalGroup;
  /** The heading's id, where the keyboard goes after the decision before. */
  heading: string;
  labels: Labels;
}>();

const first = computed(() => props.group.proposals[0]);
/** Each granularity proposed and how often, where the proposals differ. */
const granularities = computed(() => {
  const counts = new Map<string | null, number>();
  for (const { granularity } of props.group.proposals) counts.set(granularity, (counts.get(granularity) ?? 0) + 1);
  if (counts.size < 2) return "";
  const nameOf = (one: string | null) => (one === null ? t("conceptReview.fields.granularityNone") : (props.labels[one] ?? one));
  return [...counts].map(([one, count]) => `${nameOf(one)} (${count})`).join(", ");
});
</script>

<template>
  <h3 :id="heading" class="proposal-facts__heading" tabindex="-1">
    <bdi :lang="foreign(first)">{{ conceptName({ label: group.label, qualifier: first.qualifier }) }}</bdi>
    {{ " " }}<span class="status-badge neutral">{{ t(`interpretation.concepts.classes.${group.concept_class}`) }}</span>
  </h3>
  <dl v-if="group.operator_iri || group.content || granularities" class="facts">
    <div v-if="group.operator_iri">
      <dt>{{ t("conceptReview.item.operator") }}</dt>
      <dd>{{ labels[group.operator_iri] ?? group.operator_iri }}</dd>
    </div>
    <div v-if="group.content">
      <dt>{{ t("conceptReview.item.content") }}</dt>
      <dd>
        <bdi :lang="foreign(group.content)">{{ conceptName(group.content) }}</bdi>
        – {{ t(`conceptReview.item.contentState.${group.content.state}`) }}
      </dd>
    </div>
    <div v-if="granularities">
      <dt>{{ t("conceptReview.fields.granularity") }}</dt>
      <dd>{{ granularities }}</dd>
    </div>
  </dl>
  <p v-if="group.count > group.proposals.length">
    {{ t("conceptReview.item.most", { count: group.count, shown: group.proposals.length }) }}
  </p>
  <p v-else class="proposal-facts__count">{{ t("conceptReview.item.count", { count: group.count }) }}</p>
</template>

<style scoped>
.proposal-facts__heading {
  margin: 0;
  overflow-wrap: anywhere;
}

.proposal-facts__count {
  margin: 0;
  color: var(--text-muted);
}
</style>
