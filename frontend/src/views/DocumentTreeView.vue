<script setup lang="ts">
/**
 * A document's tree page (plan M1 9.7-9.9, Paket 9c J2): its nodes and statements as a tree (TreeView), the
 * row chosen - in its form where the tree is open, as it reads where not (RowPanel) - and under it the source:
 * a page of the conversion the document was read off, the blocks the row's anchors name marked (SourcePane).
 * The row chosen and the page of the source stand in the address (?zeile=node:<id>&seite=3), so back, forward
 * and a reload keep them; a row chosen goes to the page of its first anchor, the keyboard staying in the tree,
 * and an anchor's page takes the keyboard along to the source. A saved change reads the tree again, the row
 * staying chosen; a row found gone leaves the address. Where a later reading fails the tree stays, the
 * failure said above it (Paket 9c2 K12). A draft not yet saved is asked about before another row or another
 * page takes its place, the browser asking before the tab closes (K8); another page of the source keeps it.
 * A statement chosen in a tree open to the caller has its anchor chosen in the source, which goes to its
 * draft (Paket 9c2b L3, L9). There a node is added at the tree's top (TreeTools), or a node or a statement under
 * a node chosen, in the panel (L4); added, the tree is read again and the new row chosen; another row chosen lets
 * it go, a draft with entries asked about first (L10). There, too, the tree is checked again, its job followed
 * (TreeTools, Paket 9c2c M6), and an editor sets a row's review status in the panel (M2). Wide, the tree and the
 * side stand side by side. Reached at a row - a finding's link, a bookmark, back or a reload -, the tree's first
 * reading brings that row into sight with the keyboard, where that rests nowhere else; a row it does not hold
 * is said above the tree and the panel and by a region the page holds from the start, and leaves the address
 * (Paket 9d3 Q1, Q2). Wide, the side scrolls on its own beside the tree; a button after the tree leads to the
 * panel, and the side leads back to the row and on to the source (UI review M1).
 *
 * An account that only reads the document (plan M4v A5) is told once, at the top, where its wording is withheld
 * (WithheldNote). The source is left out where its blocks are not told - not asked for with the wording withheld, taken
 * away where they are refused -, and with it every way to it; nothing is asked for that is the editors'. Withdrawn while
 * it is read, a row or a page of the source finds it gone: the tree is read again, which says so and leads on.
 */
import { computed, nextTick, onMounted, ref, toRef, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import ConfirmDialog from "@/components/ConfirmDialog.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import RowPanel from "@/components/RowPanel.vue";
import SourcePane from "@/components/SourcePane.vue";
import TreeSideWays from "@/components/TreeSideWays.vue";
import TreeTools from "@/components/TreeTools.vue";
import TreeView from "@/components/TreeView.vue";
import WithheldNote from "@/components/WithheldNote.vue";
import { curriculaBack } from "@/curriculaPlace";
import { ROW_PARAM, useDocumentTree } from "@/documentTree";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { useLeaveGuard } from "@/leaveGuard";
import { pageTitle } from "@/pageTitle";
import { useTreeAdding } from "@/treeAdding";
import { useTreeAddress } from "@/treeAddress";
import { useTreeJumps } from "@/treeJumps";

const props = defineProps<{ id: string }>();
const route = useRoute();
const curricula = curriculaBack(useRouter());
const { document: document_, tree, form, rows, loading, missing, hidden, failure, load } = useDocumentTree(
  toRef(props, "id"),
);
const { notHeld, said, forgetNotHeld, sayNotHeld, addressed, selectedRow, selected, page, cited, showPage, leaveRow, atOwnRoute } =
  useTreeAddress(rows);
// a change not yet saved in the row's form: another row or page takes it along, another page of the source not
const draftOpen = ref(false);
const { leaving, answer } = useLeaveGuard(draftOpen, {
  goesWith: (to, from) => to.path !== from.path || to.query[ROW_PARAM] !== from.query[ROW_PARAM],
});

const heading = computed(() =>
  document_.value
    ? t(document_.value.may_edit ? "documents.tree.heading" : "documents.tree.headingRead", { title: document_.value.title || t("documents.untitled") })
    : t("app.titles.documentTree"),
);

const source = ref<InstanceType<typeof SourcePane> | null>(null);
const panel = ref<InstanceType<typeof RowPanel> | null>(null);
const treeView = ref<InstanceType<typeof TreeView> | null>(null);
const { note: jumpNote, arrived, toPanel, toRow, toSource } = useTreeJumps({
  selected, treeView, panel, source, reading: { addressed, loading, failure, load, sayNotHeld },
});

const reader = computed(() => document_.value !== null && !document_.value.may_edit);
const rowsHeading = computed(() => t(reader.value ? "documents.tree.treeHeadingRead" : "documents.tree.treeHeading"));
/** The document whose blocks were refused to a reader. */
const refusedOf = ref<string | null>(null);
const hasSource = computed(() => tree.value?.wording === "full" && !(reader.value && refusedOf.value === props.id));

const { creating, pending, picking, discardWords: discard, createAtTop, create, answer: answerPending, created, cancel } =
  useTreeAdding({
    documentId: toRef(props, "id"),
    tree,
    selectedRow,
    selected,
    draftOpen,
    load,
    atOwnRoute,
  });

// an anchor's page is there to be read: the keyboard goes along to it
function showAnchor(at: number): void {
  showPage(at);
  source.value?.focus();
}

const treeHeading = ref<HTMLElement | null>(null);

// A reading again the reader asked for: its button goes with the notice, the keyboard to the tree's heading
// where it still rests on the button or nowhere, once the tree came or the reading failed again (as
// sectionReading.ts does for a section); overtaken by a later reading, the keyboard is left to that
async function readAgain(): Promise<void> {
  const from = document.activeElement;
  await load();
  await nextTick();
  if (loading.value) return;
  if (document.activeElement === from || focusIsFree()) treeHeading.value?.focus();
}

// the row is no more, its draft with it: out of the address, the tree read anew
function rowGone(): void {
  draftOpen.value = false;
  leaveRow();
  void load();
}

// The tree's first reading answers the address the page was reached at: the row it names into sight with the
// keyboard, once drawn, where the keyboard rests nowhere else; a row it does not hold (taken away since) said
// and out of the address. Not where a leaving transition keeps the page under the next page's address. Later
// readings leave the keyboard to the reader, and a row gone to the panel.
watch(tree, async (now, before) => {
  if (!now || before || addressed.value === null) return;
  await nextTick();
  if (!atOwnRoute()) return;
  if (!selectedRow.value) sayNotHeld();
  else if (arrived.value !== selected.value && focusIsFree()) treeView.value?.focusRow(selectedRow.value.key);
});
const side = ref<HTMLElement | null>(null);
watch(selected, (key) => {
  if (key) forgetNotHeld();
  // wide, the side scrolls on its own: another row is read from its panel's top, not where the last one was left
  if (side.value) side.value.scrollTop = 0;
});

onMounted(() => void load());
watch(
  () => props.id,
  () => {
    forgetNotHeld();
    void load();
  },
);
// The tab names the document once it is known; until then the router's name for the page stands. The
// router names the page alone on each move, the query's too (router.afterEach): named again after it.
watch([heading, () => route.fullPath], ([name]) => {
  if (atOwnRoute() && document_.value) document.title = pageTitle(name);
});
</script>

<template>
  <div class="page document-tree">
    <p class="document-tree__back">
      <RouterLink v-if="missing" class="back-link" :to="curricula">{{ t("documents.page.backToCurricula") }}</RouterLink>
      <RouterLink v-else class="back-link" :to="{ name: 'document', params: { id } }">{{ t("documents.tree.back") }}</RouterLink>
    </p>
    <h1>
      <bdi class="document-tree__title">{{ heading }}</bdi>
    </h1>

    <LoadingState v-if="loading && !tree" />
    <EmptyState
      v-else-if="missing"
      :level="2"
      :title="t('documents.page.notFoundTitle')"
      :body="t('documents.page.notFoundBody')"
    >
      <RouterLink :to="{ name: 'documents' }">{{ t("documents.page.toCurricula") }}</RouterLink>
    </EmptyState>
    <!-- no retry: none changes whose content it is -->
    <EmptyState
      v-else-if="hidden"
      :level="2"
      :title="t('conversionPage.hiddenTitle')"
      :body="t('refusals.file_hidden')"
    />
    <ErrorState
      v-else-if="failure && !tree"
      :message="failure.text"
      :reason="failure.reason"
      :explanation="failure.explanation"
      @retry="load()"
    />
    <template v-else-if="tree && form">
      <PartialState class="document-tree__partial" :notice="failure" retry @retry="readAgain" />
      <p v-if="notHeld" class="document-tree__not-held">{{ t("documents.tree.notHeld") }}</p>
      <WithheldNote v-if="document_" :document="document_" />
      <div class="document-tree__panes">
        <section class="document-tree__tree" aria-labelledby="document-tree-rows">
          <!-- tabindex -1: where the keyboard goes after a reading again -->
          <h2 id="document-tree-rows" ref="treeHeading" tabindex="-1">{{ rowsHeading }}</h2>
          <!-- keyed by the document: a check of the one before is not followed here -->
          <TreeTools :key="id" :tree="tree" :document-id="id" @create-top="createAtTop" @changed="load()" />
          <TreeView ref="treeView" v-model:selected="selected" :rows="rows" :form="form" :counts="tree.counts" />
          <!-- the next tab stop after the tree, and in sight at the screen's foot while the tree is -->
          <p v-if="selectedRow" class="document-tree__jump">
            <button type="button" class="btn secondary btn-sm" @click="toPanel">{{ t("documents.tree.jump.toPanel") }}</button>
          </p>
        </section>
        <div ref="side" class="document-tree__side">
          <TreeSideWays class="document-tree__ways" :chosen="selectedRow !== null" :source="hasSource" :note="jumpNote" @row="toRow" @source="toSource" />
          <RowPanel
            ref="panel"
            :row="selectedRow"
            :tree="tree"
            :form="form"
            :document-id="id"
            :creating="creating"
            :reader="reader"
            :source="hasSource"
            @show="showAnchor"
            @changed="load()"
            @gone="rowGone"
            @lost="load()"
            @dirty="(open) => (draftOpen = open)"
            @create="create"
            @created="created"
            @cancel="cancel"
          />
          <SourcePane
            v-if="hasSource"
            ref="source"
            :document-id="id"
            :page="page"
            :cited="cited"
            :picking="picking"
            :take-anchor="(code) => panel?.addAnchor(code) ?? 'refused'"
            @go="showPage"
            @hidden="refusedOf = id"
            @lost="load()"
          />
        </div>
      </div>
    </template>
    <ConfirmDialog
      v-if="leaving || pending"
      :title="discard.title"
      :message="discard.message"
      :confirm-label="discard.confirm"
      :cancel-label="discard.cancel"
      @confirm="leaving ? answer(true) : answerPending(true)"
      @cancel="leaving ? answer(false) : answerPending(false)"
    />
    <!-- always in the page, so a screen reader hears what it says of the address -->
    <p class="visually-hidden" role="status" data-test="tree-status">{{ said }}</p>
  </div>
</template>

<style scoped>
/* A long word breaks rather than pushing the page sideways at 320px. */
.document-tree__title {
  overflow-wrap: anywhere;
}

.document-tree__back,
.document-tree__not-held {
  margin: 0;
}

/* At the screen's foot while the tree is in sight: a row chosen far down still shows the way to its panel. */
.document-tree__jump {
  position: sticky;
  bottom: 0;
  margin: 0;
  padding-block: var(--space-1);
  background: var(--bg);
}

.document-tree__panes {
  display: grid;
  gap: var(--space-3);
}

.document-tree__tree,
.document-tree__side {
  display: grid;
  gap: var(--space-2);
  align-content: start;
  min-width: 0;
}

/* Wide, the tree beside what it chose; narrow, one under the other in that order. Wide, the side scrolls on its
   own and stays in sight however far down the tree the row was chosen. */
@media (min-width: 60rem) {
  .document-tree__panes {
    grid-template-columns: minmax(18rem, 2fr) minmax(0, 3fr);
  }

  .document-tree__side {
    position: sticky;
    top: 0;
    /* A sticky box stays inside its containing block: as tall as the viewport, the page's bottom padding (.page)
       would push it up at the page's end. Both are in rem, so this holds at any root font size. */
    max-height: calc(100dvh - var(--space-5));
    overflow-y: auto;
    /* It cuts off what stands over its edge: room for a focus ring (style.css), taken from the gaps around it, and
       kept where the keyboard scrolls something in. */
    padding: var(--space-1);
    margin-block-start: calc(-1 * var(--space-1));
    margin-inline-start: calc(-1 * var(--space-1));
    scroll-padding-block: var(--space-1);
  }
}

/* Wider still, the source beside the form, so wording and source are read side by side. */
@media (min-width: 100rem) {
  .document-tree__side {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }

  .document-tree__ways {
    grid-column: 1 / -1;
  }

  .document-tree__side > .source {
    position: sticky;
    top: 0;
    align-self: start;
  }
}
</style>
