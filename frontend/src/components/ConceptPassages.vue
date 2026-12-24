<script setup lang="ts">
/**
 * Where a concept is proposed (plan M3b H2): by document, each place named - the action and object of a statement, or
 * a title - leading to its row in the document's tree, in a line as far as they fit. The row opens in a new tab: what
 * was decided on this visit goes with the page (ConceptDecisions). A few documents show at first. One document's
 * proposal can be changed alone (ConceptEditor), as where its word means something else there.
 */
import { computed, nextTick, ref, useId } from "vue";
import { RouterLink } from "vue-router";

import type { ConceptPassage, ConceptProposal } from "@/api";
import { isolate } from "@/bidi";
import AppIcon from "@/components/AppIcon.vue";
import ConceptEditor from "@/components/ConceptEditor.vue";
import type { ConceptActs } from "@/conceptDecisions";
import type { News, ProposalFacts } from "@/conceptProposals";
import { ROW_PARAM } from "@/documentTree";
import { t } from "@/i18n/de";

const FEW = 3;

const props = defineProps<{
  label: string;
  /** The id of the concept's heading, by which the button for all is told apart. */
  heading: string;
  proposals: ConceptProposal[];
  /** What came or changed since, marked; `newsOpen`: in sight even past the first few. */
  news: News[];
  newsOpen: boolean;
  facts: ProposalFacts;
  acts: ConceptActs;
}>();
const emit = defineEmits<{ dirty: [dirty: boolean] }>();

const id = useId();
const all = ref(false);
/** The proposal changed alone. */
const editing = ref<string | null>(null);
// the one changed stays in sight, with what was typed
const shown = computed(() =>
  props.proposals.filter((one, at) => all.value || at < FEW || one.id === editing.value || (props.newsOpen && newsOf(one) !== undefined)),
);

const newsOf = ({ id: proposal }: ConceptProposal) => props.news.find((one) => one.id === proposal)?.kind;
const titleOf = (one: ConceptProposal): string => props.facts.documents[one.document_id] ?? t("conceptReview.passages.untitled");

function wordsOf({ node_id, action_text, object_text }: ConceptPassage): string {
  if (node_id) return t("conceptReview.passages.node");
  if (action_text && object_text) return t("conceptReview.passages.action", { action: isolate(action_text), object: isolate(object_text) });
  return action_text ?? object_text ?? t("conceptReview.passages.statement");
}

function rowOf(one: ConceptProposal, { node_id, statement_id }: ConceptPassage) {
  return { name: "documentTree", params: { id: one.document_id }, query: { [ROW_PARAM]: node_id ? `node:${node_id}` : `statement:${statement_id}` } };
}

async function close(): Promise<void> {
  const from = editing.value;
  editing.value = null;
  await nextTick();
  document.getElementById(`${id}-${from}`)?.focus();
}
</script>

<template>
  <div class="passages">
    <h4 class="visually-hidden">{{ t("conceptReview.passages.heading") }}</h4>
    <ul class="passages__documents">
      <li v-for="one in shown" :key="one.id">
        <div class="passages__where">
          <bdi class="passages__title">{{ titleOf(one) }}</bdi>
          <span v-if="newsOf(one)" class="status-badge info">{{ t(`conceptReview.passages.${newsOf(one)}`) }}</span>
          <span v-if="one.label !== label" class="passages__fact">
            {{ t("conceptReview.passages.spelled", { name: isolate(one.label) }) }}
          </span>
          <ul v-if="one.passages.length" class="passages__places">
            <li v-for="(passage, at) in one.passages" :key="at">
              <!-- opener: the new tab gets a copy of this one's sessionStorage, which holds the token; without it, the sign-in -->
              <RouterLink :to="rowOf(one, passage)" target="_blank" rel="opener">
                {{ t("conceptReview.passages.place", { place: at + 1, words: isolate(wordsOf(passage)) }) }}
                <AppIcon name="newTab" /><span class="visually-hidden">{{ t("conceptReview.passages.newTab") }}</span>
              </RouterLink>
            </li>
            <li v-if="one.links > one.passages.length">
              {{ t("conceptReview.passages.further", { count: one.links - one.passages.length }) }}
            </li>
          </ul>
          <span v-else class="passages__fact">{{ t("conceptReview.passages.none") }}</span>
        </div>
        <button
          :id="`${id}-${one.id}`"
          type="button"
          class="btn btn-sm secondary"
          :aria-label="t('conceptReview.passages.editNamed', { title: isolate(titleOf(one)) })"
          :aria-expanded="editing === one.id"
          @click="editing = editing === one.id ? null : one.id"
        >
          {{ t("conceptReview.passages.edit") }}
        </button>
        <ConceptEditor v-if="editing === one.id" :concept-id="one.id" :facts="facts" :acts="acts" @close="close" @dirty="emit('dirty', $event)" />
      </li>
    </ul>
    <button
      v-if="proposals.length > FEW"
      :id="`${id}-all`"
      type="button"
      class="btn btn-sm secondary"
      :aria-expanded="all"
      :aria-labelledby="`${id}-all ${heading}`"
      @click="all = !all"
    >
      {{ all ? t("conceptReview.passages.fewer") : t("conceptReview.passages.all", { count: proposals.length }) }}
    </button>
  </div>
</template>

<style scoped>
.passages {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  min-inline-size: 0;
}

.passages__documents {
  display: grid;
  gap: var(--space-0);
  justify-self: stretch;
  margin: 0;
  padding: 0;
  list-style: none;
  overflow-wrap: anywhere;
}

/* the button beside what it is of; below it where that leaves too little room */
.passages__documents > li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0 var(--space-2);
  min-inline-size: 0;
}

.passages__where {
  flex: 1 1 14rem;
}

.passages__documents > li > :deep(.concept-editor) {
  flex: 1 0 100%;
}

.passages__where,
.passages__places {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 var(--space-2);
  min-inline-size: 0;
}

.passages__places {
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: var(--step--1);
}

/* A target of 24 px of its own (WCAG 2.5.8). */
.passages__places a {
  display: inline-block;
  padding-block: var(--space-0);
}

.passages__title {
  font-weight: 600;
}

.passages__fact {
  color: var(--text-muted);
  font-size: var(--step--1);
}
</style>
