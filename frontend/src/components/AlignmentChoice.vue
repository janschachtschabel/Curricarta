<script setup lang="ts">
/**
 * An entry chosen by hand (plan M3c D4): searched (AuthorityPicker), shown with what it is to the concept, and linked
 * on the next press. What is sent is the caller's; the choice stays until that let the form go.
 */
import { nextTick, ref } from "vue";

import type { AlignmentSystem, AuthorityEntry } from "@/api";
import type { RelationFacts } from "@/alignmentList";
import { CLOSE, entryIri } from "@/alignmentWords";
import AlignmentEntry from "@/components/AlignmentEntry.vue";
import AlignmentRelation from "@/components/AlignmentRelation.vue";
import AuthorityPicker from "@/components/AuthorityPicker.vue";
import { t } from "@/i18n/de";

const props = defineProps<{ system: AlignmentSystem; facts: RelationFacts; busy: boolean }>();
const emit = defineEmits<{ link: [entry: AuthorityEntry, relation: string]; cancel: [] }>();

const entry = ref<AuthorityEntry | null>(null);
const relation = ref(props.facts.relations.includes(CLOSE) ? CLOSE : (props.facts.relations[0] ?? CLOSE));
const submit = ref<HTMLElement | null>(null);

const focusSubmit = () => submit.value?.focus();

/** The search went with the choice: the keyboard goes on to the button that links. */
async function choose(chosen: AuthorityEntry): Promise<void> {
  entry.value = chosen;
  await nextTick();
  focusSubmit();
}

defineExpose({ relation, focusSubmit });
</script>

<template>
  <div class="alignment-choice">
    <AuthorityPicker v-if="!entry" :system="system" @choose="choose" @cancel="emit('cancel')" />
    <template v-else>
      <p>{{ t("alignments.picker.chosen") }}</p>
      <AlignmentEntry
        :system="system"
        :iri="entryIri(system, entry.id)"
        :label="entry.label"
        :version="entry.version"
        :description="entry.description"
      />
      <AlignmentRelation v-model="relation" :facts="facts" />
      <div class="alignment-choice__actions">
        <button ref="submit" type="button" class="btn btn-sm primary" :aria-disabled="busy || undefined" @click="!busy && emit('link', entry, relation)">
          {{ t("alignments.picker.submit") }}
        </button>
        <button type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" @click="!busy && (entry = null)">
          {{ t("alignments.picker.again") }}
        </button>
        <button type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" @click="!busy && emit('cancel')">
          {{ t("alignments.picker.cancel") }}
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.alignment-choice {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
  max-inline-size: var(--reading-width);
}

.alignment-choice p {
  margin: 0;
}

.alignment-choice__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}
</style>
