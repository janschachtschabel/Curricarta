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
/** A content's granularity; each one proposed and how often, where the proposals differ. */
const granularity = computed(() => {
  const counts = new Map<string | null, number>();
  for (const one of props.group.proposals) counts.set(one.granularity, (counts.get(one.granularity) ?? 0) + 1);
  const nameOf = (one: string | null) => (one === null ? t("conceptReview.fields.granularityNone") : (props.labels[one] ?? one));
  return [...counts].map(([one, count]) => (counts.size > 1 ? `${nameOf(one)} (${count})` : nameOf(one))).join(", ");
});
</script>

<template>
  <div class="proposal-facts__head">
    <h3 :id="heading" class="proposal-facts__heading" tabindex="-1">
      <bdi :lang="foreign(first)">{{ conceptName({ label: group.label, qualifier: first.qualifier }) }}</bdi>
      {{ " " }}<span class="status-badge neutral">{{ t(`interpretation.concepts.classes.${group.concept_class}`) }}</span>
    </h3>
    <span v-if="group.concept_class === 'content'">{{ t("conceptReview.item.granularity", { name: granularity }) }}</span>
    <span v-if="group.count <= group.proposals.length">{{ t("conceptReview.item.count", { count: group.count }) }}</span>
  </div>
  <dl v-if="group.operator_iri || group.content" class="proposal-facts__made">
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
  </dl>
  <p v-if="group.count > group.proposals.length">
    {{ t("conceptReview.item.most", { count: group.count, shown: group.proposals.length }) }}
  </p>
</template>

<style scoped>
.proposal-facts__head,
.proposal-facts__made {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 var(--space-2);
  min-inline-size: 0;
  margin: 0;
  overflow-wrap: anywhere;
}

.proposal-facts__head > span {
  color: var(--text-muted);
}

.proposal-facts__heading {
  min-inline-size: 0;
  margin: 0;
  overflow-wrap: anywhere;
}

/* a competency's parts, one after the other in a line */
.proposal-facts__made > div {
  display: flex;
  gap: var(--space-1);
  min-inline-size: 0;
}

.proposal-facts__made dt {
  font-weight: 600;
}

.proposal-facts__made dd {
  min-inline-size: 0;
  margin: 0;
}
</style>
