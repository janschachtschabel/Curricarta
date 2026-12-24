<script setup lang="ts">
/** The fields of a concept that is changed (plan M3b H2; ConceptEditor.vue): sent are those that differ, and only then. */
import { ref } from "vue";

import type { Concept, ConceptFields } from "@/api";
import ConceptFieldset from "@/components/ConceptFieldset.vue";
import { useConceptDraft } from "@/conceptDraft";
import type { ProposalFacts } from "@/conceptProposals";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";

const props = defineProps<{ prefix: string; concept: Concept; facts: ProposalFacts; busy: boolean }>();
const emit = defineEmits<{ save: [fields: Partial<ConceptFields>]; dirty: [dirty: boolean] }>();

const submit = ref<HTMLElement | null>(null);
const { draft, changes, dirty, faults, status, ready, atField } = useConceptDraft(
  props.prefix,
  () => ({ label: props.concept.label, qualifier: props.concept.qualifier, granularity: props.concept.granularity }),
  submit,
  (now) => emit("dirty", now),
);
const unchanged = ref("");

function save(): void {
  unchanged.value = "";
  if (props.busy || !ready()) return;
  if (dirty.value) emit("save", changes.value);
  else unchanged.value = sayAnew(unchanged.value, t("conceptReview.editor.unchanged"));
}

defineExpose({ atField, toQualifier: () => document.getElementById(`${props.prefix}-qualifier`)?.focus() });
</script>

<template>
  <form class="concept-editor-form" novalidate @submit.prevent="save">
    <ConceptFieldset
      v-model="draft"
      :prefix="prefix"
      :concept-class="concept.concept_class"
      :language="concept.language"
      :facts="facts"
      :faults="faults"
    />
    <button ref="submit" type="submit" class="btn btn-sm primary" :aria-disabled="busy || undefined">{{ t("conceptReview.editor.save") }}</button>
    <p role="status">{{ unchanged }}</p>
    <p class="visually-hidden" role="status">{{ status }}</p>
  </form>
</template>

<style scoped>
.concept-editor-form {
  justify-self: stretch;
  min-inline-size: 0;
}

.concept-editor-form p {
  margin: 0;
}
</style>
