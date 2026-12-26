<script setup lang="ts">
/**
 * The top of a document's page, under its heading: its main next step - opening the tree - and a way to each of
 * the sections the page shows, in its order, each by its heading's words (UI review m10: the step was an inline
 * link among the facts of a page of ten sections). Each section's heading takes the keyboard (tabindex -1).
 */
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { CurriculumDocument } from "@/api";
import { toldOf } from "@/documentReading";
import { focusById } from "@/focusRescue";
import { t } from "@/i18n/de";
import { isEditor } from "@/session";

const props = defineProps<{ document: CurriculumDocument }>();

/** A section's way, while the page shows it. */
const when = (shown: boolean, id: string, label: string) => (shown ? [{ id, label }] : []);
// the sections the page shows, in its order, each by its heading's words: a way to each from the top of a long page
const sections = computed(() => {
  const shown = props.document;
  const mem = shown.mem !== null;
  const { working, runs, content, publication, graph, memExport } = toldOf(shown);
  return [
    { id: "document-facts", label: t("documents.page.facts.heading") },
    ...when(content && shown.sector === "school", "document-counted", t("documents.page.counted.heading")),
    { id: "document-source", label: t("documents.page.source.heading") },
    ...when(mem, "document-mem", t("mem.origin.heading")),
    ...when(content, "document-scope", t("documents.page.scope.heading")),
    ...when(content, "document-assessments", t("documents.page.assessments.heading")),
    ...when(working, "document-extraction", mem ? t("mem.job.heading") : t("documents.page.extraction")),
    ...when(working && !mem, "document-units", t("documents.units.heading")),
    ...when(working, "document-findings", t("documents.findings.heading")),
    ...when(working, "document-interpretation", t("interpretation.heading")),
    ...when(content && shown.sector === "vocational", "document-occupation", t("occupations.heading")),
    { id: "document-edition", label: t("documents.page.edition.heading") },
    // as DocumentFreeze offers itself
    ...when(isEditor() && shown.frozen_at === null, "document-freeze", t("documents.page.freeze.heading")),
    ...when(publication, "document-publication", t("documents.page.publication.heading")),
    ...when(graph, "document-kern-export", t("documents.page.kernExport.heading")),
    ...when(memExport, "document-export", t("mem.export.heading")),
    ...when(runs, "document-runs", t("documents.page.runs")),
  ];
});
</script>

<template>
  <div class="document-ways">
    <p v-if="toldOf(document).content">
      <RouterLink class="btn primary" data-test="open-tree" :to="{ name: 'documentTree', params: { id: document.id } }">
        <template v-if="document.may_edit">{{ t("documents.page.treeLink") }}</template>
        <template v-else>{{ t("documents.page.treeLinkRead") }}</template>
      </RouterLink>
    </p>
    <nav data-test="document-sections" :aria-label="t('documents.page.sections')">
      <ul>
        <li v-for="part in sections" :key="part.id">
          <!-- the keyboard to the section's heading, not the address's fragment: the router took that for a move and
               named the tab anew without the document (focusRescue.ts) -->
          <a class="section-link" :href="`#${part.id}`" @click.prevent="focusById(part.id)">{{ part.label }}</a>
        </li>
      </ul>
    </nav>
  </div>
</template>

<style scoped>
.document-ways p {
  margin: 0 0 var(--space-2);
}

.document-ways ul {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-3);
  margin: 0;
  padding: 0;
  list-style: none;
}
</style>
