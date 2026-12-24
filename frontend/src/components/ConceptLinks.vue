<script setup lang="ts">
/**
 * The concepts a statement, one of its decompositions or a node's title is linked to (plan M3b H1): each by its name
 * and class, how the concept itself stands, the words that name it, who linked it and its review. Another concept is
 * chosen in place of one, or one added (ConceptPicker), at one place below the list: what was typed there stays while
 * the links are read again. Linked, the keyboard goes to the link; let go, back to the button that opened it.
 */
import { computed, nextTick, ref, useId } from "vue";

import type { ConceptHit, ConceptLink, LinkHolder } from "@/api";
import { isolate } from "@/bidi";
import ConceptPicker from "@/components/ConceptPicker.vue";
import InterpretationMarks from "@/components/InterpretationMarks.vue";
import InterpretationReview from "@/components/InterpretationReview.vue";
import { t } from "@/i18n/de";
import { conceptName } from "@/interpretationWords";
import type { Notice } from "@/notice";
import type { RowActs } from "@/rowInterpretation";

const props = defineProps<{
  links: ConceptLink[];
  holder: LinkHolder;
  /** What the concepts are of, in words, where the page shows several. */
  name?: string;
  documentId: string;
  acts: RowActs;
  /** `edit`: reviewed, chosen and added; `reset`: only taken back, as of an outdated decomposition; `read`: read. */
  mode: "edit" | "reset" | "read";
}>();

const id = useId();
/** The picker open: for the link to replace, or to add one (`null`). */
const picking = ref<{ replaces: string | null; relation: ConceptLink["relation"] } | null>(null);
const busy = ref(false);
const problem = ref<Notice | null>(null);

const conceptClass = computed(() => (picking.value?.relation === "expresses" ? "competency" : "content"));
const openerId = (link: string | null) => `${id}-opener-${link ?? "add"}`;
const isOpen = (link: string | null) => picking.value !== null && picking.value.replaces === link;

function facts({ concept }: ConceptLink): string {
  return t("interpretation.concepts.facts", {
    kind: t(`interpretation.concepts.classes.${concept.concept_class}`),
    state: t(`interpretation.concepts.states.${concept.state}`),
  });
}

function pick(link: ConceptLink | null): void {
  problem.value = null;
  const same = isOpen(link?.id ?? null);
  picking.value = same ? null : { replaces: link?.id ?? null, relation: link?.relation ?? "mentions" };
}

function cancel(): void {
  const from = picking.value?.replaces ?? null;
  picking.value = null;
  // the link may have gone while the picker was open: then the button to add one is there
  (document.getElementById(openerId(from)) ?? document.getElementById(openerId(null)))?.focus();
}

async function choose(hit: ConceptHit): Promise<void> {
  if (busy.value) return;
  // the link to replace as it stands now; else one to this concept already there, which the server wants named
  const replaced = props.links.find((link) => link.id === picking.value?.replaces);
  const there = props.links.find((link) => link.concept.id === hit.id);
  busy.value = true;
  problem.value = null;
  const done = await props.acts.link(props.holder, hit, replaced ?? there ?? null);
  busy.value = false;
  if ("problem" in done) {
    problem.value = done.problem;
    return;
  }
  picking.value = null;
  await nextTick();
  document.getElementById(`${id}-${done.link}`)?.focus();
}
</script>

<template>
  <div class="concept-links">
    <ul v-if="links.length" class="concept-links__list">
      <!-- tabindex -1: where the keyboard goes once the link was chosen -->
      <li v-for="link in links" :id="`${id}-${link.id}`" :key="link.id" class="concept-links__item" tabindex="-1">
        <p>
          <bdi class="concept-links__name" :lang="link.concept.language">{{ conceptName(link.concept) }}</bdi>
          <span class="concept-links__fact">{{ facts(link) }}</span>
        </p>
        <p v-if="link.mention_text" class="concept-links__fact">
          {{ t("interpretation.concepts.mention", { words: isolate(link.mention_text) }) }}
        </p>
        <InterpretationMarks :row="link" />
        <!-- of a decomposition it is said there -->
        <p v-if="!link.applies && holder.kind !== 'decomposition'" class="concept-links__fact">{{ t("interpretation.row.notApplies") }}</p>
        <template v-if="link.applies && mode !== 'read'">
          <p v-if="link.stale && mode === 'edit'" class="concept-links__fact">
            {{ t("interpretation.row.stale") }} {{ t("interpretation.row.staleLink") }}
          </p>
          <InterpretationReview
            kind="concept_link"
            :row="link"
            :name="conceptName(link.concept)"
            :acts="acts"
            :reset-only="link.stale || mode === 'reset'"
          />
          <button
            v-if="mode === 'edit'"
            :id="openerId(link.id)"
            type="button"
            class="btn btn-sm secondary concept-links__button"
            :aria-label="t('interpretation.concepts.otherNamed', { name: conceptName(link.concept) })"
            :aria-expanded="isOpen(link.id) ? 'true' : 'false'"
            @click="pick(link)"
          >
            {{ t("interpretation.concepts.other") }}
          </button>
        </template>
      </li>
    </ul>
    <template v-if="mode === 'edit'">
      <button
        :id="openerId(null)"
        type="button"
        class="btn btn-sm secondary concept-links__button"
        :aria-label="name && t('interpretation.concepts.addNamed', { name })"
        :aria-expanded="isOpen(null) ? 'true' : 'false'"
        @click="pick(null)"
      >
        {{ t("interpretation.concepts.add") }}
      </button>
      <ConceptPicker
        v-if="picking"
        :key="picking.replaces ?? 'add'"
        :concept-class="conceptClass"
        :document-id="documentId"
        :busy="busy"
        :problem="problem"
        @choose="choose"
        @cancel="cancel"
      />
    </template>
  </div>
</template>

<style scoped>
.concept-links,
.concept-links__item {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
}

.concept-links__list {
  display: grid;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.concept-links__item {
  overflow-wrap: anywhere;
}

.concept-links p {
  margin: 0;
}

.concept-links__name {
  margin-inline-end: var(--space-1);
  font-weight: 600;
}

.concept-links__fact {
  color: var(--text-muted);
  font-size: var(--step--1);
}

.concept-links__button {
  justify-self: start;
}
</style>
