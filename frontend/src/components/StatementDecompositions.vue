<script setup lang="ts">
/**
 * What a statement was decomposed into (plan M3b H1): each action with its object and what qualifies it, in the
 * statement's own words and by the labels of the lists, what the back check found, said to an editor, its review and
 * its concepts (ConceptLinks). One read from another wording says that it is outdated and what brings a new one, and may be turned down; one
 * that applies no more, or was rejected, takes no concept. Who only reads the document (`reader`) changes nothing of it,
 * is told that its wording is withheld where it is, and nothing of the back check, a hint to who works on it.
 */
import { computed } from "vue";

import type { Decomposition } from "@/api";
import ConceptLinks from "@/components/ConceptLinks.vue";
import InterpretationMarks from "@/components/InterpretationMarks.vue";
import InterpretationReview from "@/components/InterpretationReview.vue";
import { t } from "@/i18n/de";
import { byPerson, checkWords, decidedOn, FIELDS, LISTED } from "@/interpretationWords";
import { labelOf } from "@/lexiconWords";
import { statusOf } from "@/reviewStatus";
import type { RowActs } from "@/rowInterpretation";

const props = defineProps<{
  decompositions: Decomposition[];
  /** Each value of a list by its label. */
  labels: Record<string, string>;
  documentId: string;
  acts: RowActs;
  /** The caller may read the document, not edit it. */
  reader?: boolean;
}>();

const shown = computed(() => props.decompositions.map((one) => ({ one, notes: props.reader ? [] : checkWords(one.checks), ...standing(one) })));

/** What is said of one that is not simply current, and what may be done with it and with its concepts. */
function standing(one: Decomposition): { said: string[]; mode: "edit" | "reset" | "read" } {
  if (props.reader) return { said: one.stale ? [t("interpretation.row.stale")] : [], mode: "read" };
  if (!one.applies) return { said: [t("interpretation.row.notApplies")], mode: "read" };
  if (one.stale) {
    // a concept a person chose keeps it, whatever is taken back
    const kept = one.links.some(byPerson);
    const decided = decidedOn(one) || one.links.some(decidedOn);
    const next = kept ? "staleKept" : decided ? "staleDecided" : "staleReplaced";
    return { said: [t("interpretation.row.stale"), t(`interpretation.row.${next}`)], mode: "reset" };
  }
  return { said: [], mode: statusOf(one.review_status) === "rejected" ? "read" : "edit" };
}

/** What it is told by: its action; every one has one, so none told is one withheld. */
const nameOf = (one: Decomposition) => one.action_text ?? t("documents.withheld.short");
/** The fields given, in words; the action always. */
function fieldsOf(one: Decomposition): { field: (typeof FIELDS)[number]; words: string }[] {
  return FIELDS.flatMap((field) => {
    const value = field === "action_text" ? nameOf(one) : one[field];
    return value ? [{ field, words: LISTED.has(field) ? labelOf(props.labels, value) : value }] : [];
  });
}
</script>

<template>
  <ol class="decompositions">
    <li v-for="{ one, notes, said, mode } in shown" :key="one.id" class="decompositions__item">
      <dl class="decompositions__fields">
        <template v-for="{ field, words } in fieldsOf(one)" :key="field">
          <dt>{{ t(`interpretation.decomposition.fields.${field}`) }}</dt>
          <dd><bdi>{{ words }}</bdi></dd>
        </template>
      </dl>
      <InterpretationMarks :row="one" />
      <p v-if="said.length" class="decompositions__said">{{ said.join(" ") }}</p>
      <div v-if="notes.length">
        <h5>{{ t("interpretation.decomposition.notes") }}</h5>
        <ul>
          <li v-for="note in notes" :key="note">{{ note }}</li>
        </ul>
      </div>
      <InterpretationReview
        v-if="one.applies && !reader"
        kind="decomposition"
        :row="one"
        :name="nameOf(one)"
        :acts="acts"
        :outdated="one.stale"
      />
      <div v-if="one.links.length || mode === 'edit'" class="decompositions__concepts">
        <h5>{{ t("interpretation.concepts.heading") }}</h5>
        <p v-if="!one.links.length">{{ t("interpretation.concepts.none") }}</p>
        <ConceptLinks
          :links="one.links"
          :holder="{ kind: 'decomposition', id: one.id }"
          :name="nameOf(one)"
          :document-id="documentId"
          :acts="acts"
          :mode="mode"
        />
      </div>
    </li>
  </ol>
</template>

<style scoped>
.decompositions {
  display: grid;
  gap: var(--space-3);
  margin: 0;
  padding: 0;
  list-style: none;
}

.decompositions__item {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
  padding-block-start: var(--space-2);
  border-block-start: 1px solid var(--border);
  overflow-wrap: anywhere;
}

.decompositions__fields {
  display: grid;
  gap: var(--space-0);
  margin: 0;
}

.decompositions__fields dt {
  color: var(--text-muted);
  font-size: var(--step--1);
}

.decompositions__fields dd,
.decompositions__item h5,
.decompositions__item p,
.decompositions__item ul {
  margin: 0;
}

.decompositions__concepts {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
}
</style>
