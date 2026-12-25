<script setup lang="ts">
/**
 * What was decided on this visit, the last first (plan M3b H2; conceptDecisions.ts): a merge and a rejection with the
 * button that takes them back - in place of a question before -, a confirmation with the concept to be renamed. What
 * stands in the way of taking back is named, and opened here (ConceptEditor). To the page of the concept that stands
 * now, where it is linked to authority data, leads a link: from the list of proposals it is gone.
 */
import { nextTick, ref } from "vue";
import { RouterLink } from "vue-router";

import { isolate } from "@/bidi";
import AppIcon from "@/components/AppIcon.vue";
import ConceptEditor from "@/components/ConceptEditor.vue";
import ConceptExisting from "@/components/ConceptExisting.vue";
import ConceptProgress from "@/components/ConceptProgress.vue";
import ConceptRefusal from "@/components/ConceptRefusal.vue";
import type { ConceptActs } from "@/conceptDecisions";
import type { ProposalFacts } from "@/conceptProposals";
import type { Decision } from "@/conceptUndo";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";

defineProps<{ decisions: Decision[]; facts: ProposalFacts; acts: ConceptActs }>();
const emit = defineEmits<{ dirty: [dirty: boolean] }>();

/** The concept open below a decision. */
const open = ref<{ decision: number; concept: string } | null>(null);
/** How often something was taken back, or tried to be: each refusal is said anew. */
const tries = ref(0);
const entryId = (decision: Decision) => `concept-decision-${decision.id}`;
/** The concept confirmed, or merged into. */
const standing = ({ concept, target, undone }: Decision) => concept ?? (undone ? null : (target?.id ?? null));

function toggle(decision: Decision, concept: string): void {
  const same = open.value?.decision === decision.id && open.value.concept === concept;
  open.value = same ? null : { decision: decision.id, concept };
}

/** Undone, the button is gone: the keyboard to the entry, which says so. */
async function undo(decision: Decision, act: () => Promise<unknown> | undefined): Promise<void> {
  if (decision.run) return;
  await act();
  tries.value += 1;
  await nextTick();
  if (focusIsFree()) document.getElementById(entryId(decision))?.focus();
}

async function close(decision: Decision): Promise<void> {
  open.value = null;
  await nextTick();
  const entry = document.getElementById(entryId(decision));
  (entry?.parentElement?.querySelector<HTMLElement>("[data-test=decision-edit], [data-test=decision-undo]") ?? entry)?.focus();
}
</script>

<template>
  <section class="decisions" aria-labelledby="concept-decisions">
    <h2 id="concept-decisions" tabindex="-1">{{ t("conceptReview.decisions.heading") }}</h2>
    <p>{{ t("conceptReview.decisions.intro") }}</p>
    <ol class="decisions__list">
      <li v-for="decision in decisions" :key="decision.id">
        <div class="decisions__row">
          <p :id="entryId(decision)" tabindex="-1">
            <bdi class="decisions__name" :lang="foreign(decision.name)">{{ conceptName(decision.name) }}</bdi>
            {{ t(`conceptReview.decisions.${decision.kind}`) }}
            <bdi v-if="decision.target" class="decisions__name" :lang="foreign(decision.target)">{{ conceptName(decision.target) }}</bdi>
            <template v-if="decision.undone"> – {{ t(`conceptReview.decisions.${decision.undone}`) }}</template>
          </p>
          <button
            v-if="decision.open.length"
            type="button"
            class="btn btn-sm secondary"
            data-test="decision-undo"
            :aria-disabled="decision.run !== null || undefined"
            :aria-describedby="entryId(decision)"
            @click="undo(decision, () => acts.undo(decision))"
          >
            {{ t("conceptReview.decisions.undo") }}
          </button>
          <button
            v-if="decision.concept"
            type="button"
            class="btn btn-sm secondary"
            data-test="decision-edit"
            :aria-describedby="entryId(decision)"
            :aria-expanded="open?.decision === decision.id"
            @click="toggle(decision, decision.concept)"
          >
            {{ t("conceptReview.decisions.edit") }}
          </button>
          <!-- a new tab, since what was decided goes with this page; opener: signed in there, as in ConceptPassages -->
          <RouterLink
            v-if="standing(decision)"
            :to="{ name: 'concept', params: { id: standing(decision) } }"
            target="_blank"
            rel="opener"
            :aria-describedby="entryId(decision)"
          >
            {{ t("conceptReview.decisions.toPage") }} <AppIcon name="newTab" /><span class="visually-hidden">{{ t("conceptReview.decisions.newTab") }}</span>
          </RouterLink>
        </div>
        <p v-if="decision.elsewhere && decision.elsewhere < decision.total">
          {{ t("conceptReview.decisions.elsewherePart", { count: decision.elsewhere, total: decision.total }) }}
        </p>
        <p v-if="decision.target && !decision.undone" class="field__hint">{{ t("conceptReview.decisions.mergeHint") }}</p>
        <template v-if="decision.target && decision.keeping.length">
          <p>{{ t("conceptReview.decisions.keeping", { name: isolate(conceptName(decision.target)) }) }}</p>
          <ul>
            <li v-for="one in decision.keeping" :key="one.id"><bdi :lang="foreign(one)">{{ conceptName(one) }}</bdi></li>
          </ul>
        </template>
        <template v-if="decision.problem">
          <ConceptRefusal
            :refused="decision.problem"
            :attempt="tries"
            :busy="decision.run !== null"
            @again="undo(decision, () => decision.problem?.again?.())"
          />
          <ConceptExisting
            v-for="concept in decision.problem.code === 'stale_revision' || decision.problem.code === 'concept_decided' ? [] : decision.problem.concepts"
            :key="concept"
            :concept-id="concept"
            :ways="['open']"
            @open="toggle(decision, concept)"
          />
        </template>
        <ConceptProgress :run="decision.run" />
        <ConceptEditor
          v-if="open?.decision === decision.id"
          :key="open.concept"
          :concept-id="open.concept"
          :facts="facts"
          :acts="acts"
          @close="close(decision)"
          @dirty="emit('dirty', $event)"
        />
      </li>
    </ol>
  </section>
</template>

<style scoped>
.decisions,
.decisions__list,
.decisions__list > li {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  min-inline-size: 0;
}

/* a decision and what takes it back, side by side */
.decisions__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-0) var(--space-2);
  min-inline-size: 0;
}

.decisions h2,
.decisions p {
  margin: 0;
}

.decisions__list {
  gap: var(--space-2);
  justify-self: stretch;
  margin: 0;
  padding: 0;
  list-style: none;
  overflow-wrap: anywhere;
}

.decisions__list ul {
  margin: 0;
}

.decisions__name {
  font-weight: 600;
}
</style>
