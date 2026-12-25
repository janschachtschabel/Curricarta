<script setup lang="ts">
/**
 * What was decided on this visit, the last first (plan M3c D4; alignmentDecisions.ts), each with the button that takes
 * it back; a case closed has none, nor one decided on again. Where the relation was changed, it is named.
 */
import { ref } from "vue";

import type { Labels } from "@/api";
import { decisionId, type AlignmentActs, type AlignmentDecision } from "@/alignmentDecisions";
import ConceptRefusal from "@/components/ConceptRefusal.vue";
import { t } from "@/i18n/de";

defineProps<{
  decisions: AlignmentDecision[];
  /** The relations by their German labels. */
  labels: Labels;
  acts: AlignmentActs;
  /** The account decides on nothing (any more). */
  closed: boolean;
}>();

/** How often something was taken back, or tried to be: each refusal is said anew. */
const tries = ref(0);

async function run(act: () => Promise<unknown> | undefined): Promise<void> {
  await act();
  tries.value += 1;
}
</script>

<template>
  <section class="alignment-decisions" aria-labelledby="alignment-decisions">
    <h2 id="alignment-decisions" tabindex="-1">{{ t("alignments.decisions.heading") }}</h2>
    <p>{{ t("alignments.decisions.intro") }}</p>
    <ol>
      <li v-for="decision in decisions" :key="decision.id">
        <div class="alignment-decisions__row">
          <!-- tabindex -1: where the keyboard goes once the button went -->
          <p :id="decisionId(decision)" tabindex="-1">
            <bdi class="alignment-decisions__name">{{ decision.name }}</bdi>
            {{ t(`alignments.decisions.${decision.kind}`) }}
            <bdi v-if="decision.target" class="alignment-decisions__name">{{ decision.target }}</bdi>
            ({{ t(`alignments.systems.${decision.system}`) }})<template v-if="decision.relation">
              – {{ t("alignments.decisions.relation", { relation: labels[decision.relation] ?? decision.relation }) }}</template><template v-if="decision.undone">
              – {{ t(`alignments.decisions.${decision.undone}`) }}</template>
          </p>
          <button
            v-if="decision.back && !closed"
            :id="`${decisionId(decision)}-undo`"
            type="button"
            class="btn btn-sm secondary"
            :aria-disabled="decision.busy || undefined"
            :aria-labelledby="`${decisionId(decision)}-undo ${decisionId(decision)}`"
            @click="run(() => acts.undo(decision))"
          >
            {{ t("alignments.decisions.undo") }}
          </button>
        </div>
        <ConceptRefusal
          v-if="decision.problem"
          :refused="decision.problem"
          :attempt="tries"
          :busy="decision.busy"
          @again="run(() => decision.problem?.again?.())"
        />
      </li>
    </ol>
  </section>
</template>

<style scoped>
.alignment-decisions,
.alignment-decisions ol,
.alignment-decisions li {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  min-inline-size: 0;
}

.alignment-decisions h2,
.alignment-decisions p {
  margin: 0;
}

.alignment-decisions ol {
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
  overflow-wrap: anywhere;
}

/* a decision and what takes it back, side by side */
.alignment-decisions__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-0) var(--space-2);
  min-inline-size: 0;
}

.alignment-decisions__name {
  font-weight: 600;
}
</style>
