<script setup lang="ts">
/**
 * What a concept is called and how fine it is, as fields (plan M3b H2; conceptDraft.ts): its label, a qualifier that
 * tells homonyms apart, and - a content's alone - its granularity from the list the server offers. A problem stands
 * at its field.
 */
import type { ConceptClass, ConceptFields } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import { UNDECIDED, type Field } from "@/conceptDraft";
import type { ProposalFacts } from "@/conceptProposals";
import { requiredLabel } from "@/formWords";
import { t } from "@/i18n/de";
import { foreign } from "@/interpretationWords";

const props = defineProps<{
  modelValue: ConceptFields;
  /** Its fields' controls are `<prefix>-<field>`. */
  prefix: string;
  conceptClass: ConceptClass;
  /** The label's language. */
  language: string;
  facts: ProposalFacts;
  faults: Partial<Record<Field, string>>;
}>();
const emit = defineEmits<{ "update:modelValue": [fields: ConceptFields] }>();

function set(field: Field, event: Event): void {
  const { value } = event.target as HTMLInputElement | HTMLSelectElement;
  emit("update:modelValue", { ...props.modelValue, [field]: field === "granularity" ? value || null : value });
}

function describedBy(field: Field, hint: boolean): string | undefined {
  const ids = [hint ? `${props.prefix}-${field}-hint` : "", props.faults[field] ? `${props.prefix}-${field}-error` : ""];
  return ids.filter(Boolean).join(" ") || undefined;
}
</script>

<template>
  <div class="field-grid">
    <div class="field">
      <label :for="`${prefix}-label`">{{ requiredLabel(t("conceptReview.fields.label")) }}</label>
      <input
        :id="`${prefix}-label`"
        :value="modelValue.label"
        :lang="foreign({ language })"
        type="text"
        maxlength="500"
        autocomplete="off"
        aria-required="true"
        :aria-invalid="Boolean(faults.label) || undefined"
        :aria-describedby="describedBy('label', false)"
        @input="set('label', $event)"
      />
      <p v-if="faults.label" :id="`${prefix}-label-error`" class="field__error"><AppIcon name="warning" /> {{ faults.label }}</p>
    </div>
    <div class="field">
      <label :for="`${prefix}-qualifier`">{{ t("conceptReview.fields.qualifier") }}</label>
      <input
        :id="`${prefix}-qualifier`"
        :value="modelValue.qualifier"
        type="text"
        maxlength="100"
        autocomplete="off"
        :aria-invalid="Boolean(faults.qualifier) || undefined"
        :aria-describedby="describedBy('qualifier', true)"
        @input="set('qualifier', $event)"
      />
      <p v-if="faults.qualifier" :id="`${prefix}-qualifier-error`" class="field__error">
        <AppIcon name="warning" /> {{ faults.qualifier }}
      </p>
      <p :id="`${prefix}-qualifier-hint`" class="field__hint">{{ t("conceptReview.fields.qualifierHint") }}</p>
    </div>
    <div v-if="conceptClass === 'content'" class="field">
      <label :for="`${prefix}-granularity`">{{ t("conceptReview.fields.granularity") }}</label>
      <select
        :id="`${prefix}-granularity`"
        :value="modelValue.granularity ?? ''"
        :aria-invalid="Boolean(faults.granularity) || undefined"
        :aria-describedby="describedBy('granularity', true)"
        @change="set('granularity', $event)"
      >
        <option v-if="modelValue.granularity === UNDECIDED" :value="UNDECIDED">{{ t("conceptReview.fields.granularityChoose") }}</option>
        <option value="">{{ t("conceptReview.fields.granularityNone") }}</option>
        <option v-for="one in facts.granularities" :key="one" :value="one">{{ facts.labels[one] ?? one }}</option>
      </select>
      <p v-if="faults.granularity" :id="`${prefix}-granularity-error`" class="field__error">
        <AppIcon name="warning" /> {{ faults.granularity }}
      </p>
      <p :id="`${prefix}-granularity-hint`" class="field__hint">{{ t("conceptReview.fields.granularityHint") }}</p>
    </div>
  </div>
</template>
