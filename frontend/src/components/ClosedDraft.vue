<script setup lang="ts">
/**
 * A draft the tree closed on (plan M1 9.8, Paket 9c2 K6, 9c2b L4): why it is closed, as an alert, and what the
 * user changed or entered, field by field in words, to copy - with no form left to save it. The editor and
 * the form of a row to add show it alike, and take the keyboard to it (`focus`); so the forms of the document
 * page's editor sections, by their own fields' `labels` (plan M3a L; closedDraft.ts), named by the form's heading
 * (`title`), as several may stand on the page, and no alert where the section's reading says it (`quiet`).
 */
import { computed, ref } from "vue";

import type { EditFields, FormField } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import { shownValue } from "@/formWords";
import { messages, t } from "@/i18n/de";
import { refusalText } from "@/refusals";
import { word } from "@/registerWords";

const props = defineProps<{
  code: string;
  fields: FormField[];
  changes: EditFields;
  /** The labels of the fields by their keys; the row's form's by default. */
  labels?: Readonly<Record<string, string>>;
  title?: string;
  quiet?: boolean;
}>();

const section = ref<HTMLElement | null>(null);

// what the user changed, not what another did since
const kept = computed(() =>
  Object.entries(props.changes).map(([key, value]) => ({
    key,
    label: word(props.labels ?? messages.documents.tree.fields, key),
    text: shownValue(props.fields, key, value),
  })),
);

/** The keyboard to it. */
function focus(): void {
  section.value?.focus();
}

function holdsFocus(): boolean {
  return !!section.value?.contains(document.activeElement);
}

defineExpose({ focus, holdsFocus });
</script>

<template>
  <section ref="section" class="closed-draft" tabindex="-1"
    :aria-label="title ? t('documents.tree.form.closedNamed', { title }) : t('documents.tree.form.closedLabel')">
    <h4 v-if="title">{{ title }}</h4>
    <p class="field__error" :role="quiet ? undefined : 'alert'"><AppIcon name="warning" /> {{ refusalText(code) }}</p>
    <!-- nothing entered: no draft to copy -->
    <p v-if="kept.length">{{ t("documents.tree.form.keptDraft") }}</p>
    <dl v-if="kept.length" class="facts">
      <template v-for="entry in kept" :key="entry.key">
        <dt>{{ entry.label }}</dt>
        <dd><bdi>{{ entry.text }}</bdi></dd>
      </template>
    </dl>
  </section>
</template>

<style scoped>
.closed-draft {
  display: grid;
  gap: var(--space-1);
}

.closed-draft h4,
.closed-draft p {
  margin: 0;
}

/* A wording's lines and paragraphs kept, to copy as they were written. */
.closed-draft dd {
  white-space: pre-wrap;
}
</style>
