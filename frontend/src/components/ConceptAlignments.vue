<script setup lang="ts">
/**
 * What a concept is linked to in the authority data (plan M3d A1): each entry with its system, what it is to the
 * concept, and who linked it and how far that is reviewed. The entries' addresses are links: nothing is asked of a
 * third party before one is followed.
 */
import type { Alignment, Labels } from "@/api";
import { alignmentMade } from "@/alignmentWords";
import AlignmentEntry from "@/components/AlignmentEntry.vue";
import AppIcon from "@/components/AppIcon.vue";
import { t } from "@/i18n/de";
import { byPerson } from "@/interpretationWords";
import { REVIEW_TONES, statusOf } from "@/reviewStatus";

defineProps<{
  alignments: Alignment[];
  /** The relations by their German labels. */
  labels: Labels;
}>();

const tone = ({ review_status }: Alignment) => REVIEW_TONES[statusOf(review_status) ?? "proposed"];
</script>

<template>
  <section class="concept-alignments" aria-labelledby="concept-alignments" data-test="concept-alignments">
    <h2 id="concept-alignments">{{ t("conceptPage.alignments") }}</h2>
    <p v-if="!alignments.length">{{ t("conceptPage.noAlignments") }}</p>
    <ul v-else class="concept-alignments__list">
      <li v-for="alignment in alignments" :key="alignment.id" class="concept-alignments__item">
        <AlignmentEntry
          :system="alignment.system"
          :iri="alignment.target.iri"
          :label="alignment.target.label"
          :version="alignment.target.version"
        />
        <p>{{ t("alignments.item.relation") }}: {{ labels[alignment.relation] ?? alignment.relation }}</p>
        <p>
          <span class="status-badge concept-alignments__badge" :class="tone(alignment)">
            <AppIcon v-if="!byPerson(alignment)" name="machine" /> {{ alignmentMade(alignment) }}
          </span>
        </p>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.concept-alignments {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  overflow-wrap: anywhere;
}

.concept-alignments h2,
.concept-alignments p {
  margin: 0;
}

.concept-alignments__list {
  display: grid;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.concept-alignments__item {
  display: grid;
  gap: var(--space-0);
  justify-items: start;
  min-inline-size: 0;
}

/* A sentence, not a word: it wraps where the page is narrow. */
.concept-alignments__badge {
  white-space: normal;
}
</style>
