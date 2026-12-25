<script setup lang="ts">
/**
 * An entry chosen by hand (plan M3c D4): searched (AuthorityPicker), shown with what it is to the concept, and linked
 * on the next press. What is sent is the caller's; the choice stays until that let the form go.
 */
import { nextTick, ref, useId } from "vue";

import type { AlignedClass, AlignmentSystem, AuthorityEntry } from "@/api";
import type { RelationFacts } from "@/alignmentList";
import { CLOSE, entryIri } from "@/alignmentWords";
import AlignmentEntry from "@/components/AlignmentEntry.vue";
import AlignmentRelation from "@/components/AlignmentRelation.vue";
import AppIcon from "@/components/AppIcon.vue";
import AuthorityPicker from "@/components/AuthorityPicker.vue";
import { t } from "@/i18n/de";

const props = defineProps<{ system: AlignmentSystem; conceptClass: AlignedClass; facts: RelationFacts; /** The id of the row's heading. */ heading: string; busy: boolean }>();
const emit = defineEmits<{ link: [entry: AuthorityEntry, relation: string]; cancel: [] }>();

const id = useId();
/** What was searched, for the next search. */
const words = ref("");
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
    <AuthorityPicker v-if="!entry" v-model="words" :system="system" :concept-class="conceptClass" @choose="choose" @cancel="emit('cancel')" />
    <template v-else>
      <p>{{ t("alignments.picker.chosen") }}</p>
      <AlignmentEntry
        :system="system"
        :iri="entryIri(system, entry.id)"
        :label="entry.label"
        :version="entry.version"
        :description="entry.description"
        :code="entry.code"
        :introduction="entry.introduction"
        :relation="relation"
      />
      <p v-if="entry.ambiguous"><AppIcon name="warning" /> {{ t("alignments.picker.ambiguous") }}</p>
      <AlignmentRelation v-model="relation" :facts="facts" :heading="heading" />
      <div class="alignment-choice__actions">
        <button
          :id="`${id}-link`"
          ref="submit"
          type="button"
          class="btn btn-sm primary"
          :aria-disabled="busy || undefined"
          :aria-labelledby="`${id}-link ${heading}`"
          @click="!busy && emit('link', entry, relation)"
        >
          {{ t("alignments.picker.submit") }}
        </button>
        <button
          :id="`${id}-again`"
          type="button"
          class="btn btn-sm secondary"
          :aria-disabled="busy || undefined"
          :aria-labelledby="`${id}-again ${heading}`"
          @click="!busy && (entry = null)"
        >
          {{ t("alignments.picker.again") }}
        </button>
        <button
          :id="`${id}-cancel`"
          type="button"
          class="btn btn-sm secondary"
          :aria-disabled="busy || undefined"
          :aria-labelledby="`${id}-cancel ${heading}`"
          @click="!busy && emit('cancel')"
        >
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
