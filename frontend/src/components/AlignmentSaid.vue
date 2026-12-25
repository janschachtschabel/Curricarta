<script setup lang="ts">
/**
 * What the last decision on an alignment did (plan M3c D4; ConceptSaid), with its way back beside it and the way to the
 * list of all of them.
 */
import { decisionId, type AlignmentActs, type AlignmentDecision } from "@/alignmentDecisions";
import ConceptSaid from "@/components/ConceptSaid.vue";
import { t } from "@/i18n/de";

const props = defineProps<{
  said: string;
  /** The decision last said, while it can be taken back. */
  revocable: AlignmentDecision | null;
  /** It is of two decisions, each with its own way back. */
  paired: boolean;
  /** Whether there are decisions to lead to. */
  link: boolean;
  acts: AlignmentActs;
  /** The account decides on nothing (any more). */
  closed: boolean;
}>();
const emit = defineEmits<{ height: [pixels: number] }>();

/** Not taken back, the page says why at the decision, which may be far off: the keyboard goes there. */
async function undo(decision: AlignmentDecision): Promise<void> {
  await props.acts.undo(decision);
  if (decision.problem) document.getElementById(decisionId(decision))?.focus();
}
</script>

<template>
  <ConceptSaid :said="said" :link="false" @height="emit('height', $event)">
    <button
      v-if="revocable && !closed"
      id="alignment-said-undo"
      type="button"
      class="btn btn-sm secondary"
      :aria-disabled="revocable.busy || undefined"
      :aria-labelledby="`alignment-said-undo ${decisionId(revocable)}`"
      @click="undo(revocable)"
    >
      {{ t("alignments.decisions.undo") }}
    </button>
    <a v-if="link" class="section-link" href="#alignment-decisions">{{ paired ? t("alignments.decisions.showBoth") : t("alignments.decisions.show") }}</a>
  </ConceptSaid>
</template>
