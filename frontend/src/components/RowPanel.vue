<script setup lang="ts">
/**
 * The row chosen in a document's tree (plan M1 9.7/9.8, Paket 9c2 K2/K3/K6): where the tree is open, its form
 * (RowEditor) with its origin, status and anchors beside (RowDetail without fields); else the row as it reads,
 * with why it only reads - the document's state (`tree.closed`), or the caller's role. A change the closing
 * tree refused keeps its editor, the draft shown to copy, until another row is chosen - so does a draft the
 * tree, read anew, closed under. A row found gone is said in a status line the panel holds from the start,
 * the keyboard taken to the panel's heading, not lost with the editor. An anchor chosen in the source goes on to
 * the editor (`addAnchor`). Where the tree is open a node chosen offers a node or a statement to add under it
 * (RowActions); a row being added (`creating`, the view's) takes the place of the row chosen (RowCreator), the
 * keyboard at the heading as it begins, is cancelled or is added - not where another row chosen ends it. A row
 * taken away is said here, the keyboard at the heading: deleted, it leaves the address; rejected, changed
 * meanwhile or closed to change, the tree is read again. An editor sets the row's review status here
 * (ReviewToggles, Paket 9c2c M2/M3): set or changed meanwhile, it is said here and the tree read again, the keyboard
 * left on its toggle; closed to change, the toggles go with the tree read again, the keyboard to the heading; the
 * row no more, as a row found gone; refused to the caller's role, only said. A node's or a statement's levels, time
 * spans and workloads stand under its form (ValueSection, plan M3a G), set as a whole: saved, or a value's review
 * status set - the holder's revision moved with it -, the tree is read again; a draft of them is a draft as the
 * form's is, to the leave guard and where the tree closes under it. A node's placements stand under its values
 * (NodePlacements, plan M3a K), with the time spans and workloads of each, and are so too. What was read of the
 * row stands last (RowInterpretation, plan M3b H1).
 *
 * To who only reads the document (`reader`, plan M4v A5) nothing is offered to change nor asked for that is refused to
 * them, and that it only reads is said by their role, not by the document's state, which no act of theirs would change.
 */
import { computed, nextTick, ref, useId, watch } from "vue";

import type { Form, Tree } from "@/api";
import InterpretationNext from "@/components/InterpretationNext.vue";
import RowActions from "@/components/RowActions.vue";
import RowCreator from "@/components/RowCreator.vue";
import RowDetail from "@/components/RowDetail.vue";
import RowEditor from "@/components/RowEditor.vue";
import RowInterpretation from "@/components/RowInterpretation.vue";
import NodePlacements from "@/components/NodePlacements.vue";
import ReviewToggles from "@/components/ReviewToggles.vue";
import ValueSection from "@/components/ValueSection.vue";
import type { Row, RowKey } from "@/documentTree";
import { t } from "@/i18n/de";
import type { AnchorTaking } from "@/anchorDraft";
import { wayKind } from "@/interpretationWay";
import { sayAnew } from "@/liveRegion";
import type { CreateTarget } from "@/rowCreate";
import { dropWords, type DropOutcome } from "@/rowDrop";
import { panelHeading } from "@/rowHeading";
import { reviewWords, type ReviewOutcome } from "@/rowReview";
import type { HolderKey } from "@/valueHolder";

const props = withDefaults(
  defineProps<{
    row: Row | null;
    tree: Tree;
    form: Form;
    documentId: string;
    creating?: CreateTarget | null;
    /** The caller may read the document, not edit it. */
    reader?: boolean;
    /** The page shows the source. */
    source?: boolean;
  }>(),
  { creating: null, source: true },
);
const emit = defineEmits<{
  show: [page: number];
  changed: [];
  gone: [];
  /** The document is no longer the caller's to read. */
  lost: [];
  dirty: [open: boolean];
  create: [kind: "node" | "statement"];
  created: [key: RowKey, target: CreateTarget];
  cancel: [];
}>();

const headingId = useId();
const headingRef = ref<HTMLElement | null>(null);
const editor = ref<InstanceType<typeof RowEditor> | null>(null);
const creator = ref<InstanceType<typeof RowCreator> | null>(null);
const placements = ref<InstanceType<typeof NodePlacements> | null>(null);
// the row whose change the closing tree refused: its editor stays, the draft shown to copy
const refused = ref<RowKey | null>(null);
const status = ref("");
// a draft open in the editor, of the row's fields, of its values and of a node's placements
const fieldsOpen = ref(false);
const valuesOpen = ref(false);
const placementsOpen = ref(false);
const draftOpen = computed(() => fieldsOpen.value || valuesOpen.value || placementsOpen.value);

const editing = computed(() => !!props.row && (props.tree.editable || refused.value === props.row.key));
const reason = computed(() => {
  if (props.tree.editable || props.reader) return null;
  return props.tree.closed ? t(`documents.tree.closed.${props.tree.closed}`) : t("documents.tree.closed.noRole");
});

const heading = computed(() => panelHeading(props.row, props.creating));

// the row just added, chosen as the tree is read again: the word that it was added stays for it, and the
// keyboard goes to its heading once the heading names it
let added: RowKey | null = null;

watch(
  () => props.row?.key,
  (key) => {
    if (key !== refused.value) refused.value = null;
    if (key && key === added) toHeading();
    else if (key) status.value = "";
    added = null;
  },
);
// The tree read anew closed under an open draft: its editor stays, the draft shown to copy. Closed to the
// caller's role alone, the row reads as it reads, with that reason
watch(
  () => props.tree,
  (now) => {
    // the editor's draft: a row being added keeps its own (RowCreator's closedBy)
    if (now.closed && draftOpen.value && props.row && !props.creating) refused.value = props.row.key;
    else if (!now.closed && !now.editable) refused.value = null;
  },
);

// a row to add begins: the keyboard to the heading that says so, the button that began it gone or elsewhere;
// what was said of the row before goes
watch(
  () => props.creating,
  (now, was) => {
    if (!now || was) return;
    status.value = "";
    toHeading();
  },
);

function toHeading(): void {
  void nextTick(() => headingRef.value?.focus());
}

// heard even where the form went meanwhile (RowCreator's onCreated): the view reads the tree again
function created(key: RowKey, target: CreateTarget): void {
  // the keyboard follows the new row only while its form is still shown
  if (props.creating === target) added = key;
  status.value = sayAnew(status.value, t("documents.tree.create.created"));
  emit("created", key, target);
}

function cancel(): void {
  toHeading();
  emit("cancel");
}

function dirty(open: boolean, of: "fields" | "values" | "placements" = "fields"): void {
  ({ fields: fieldsOpen, values: valuesOpen, placements: placementsOpen })[of].value = open;
  emit("dirty", draftOpen.value);
}

function closed(): void {
  refused.value = props.row?.key ?? null;
  emit("changed");
}

function gone(words = t("documents.tree.gone")): void {
  status.value = sayAnew(status.value, words);
  toHeading();
  emit("gone");
}

// a placement of the node gone as its values were saved: the node stays, the tree is read again
function placementGone(): void {
  status.value = sayAnew(status.value, t("documents.tree.placements.gone"));
  toHeading();
  emit("changed");
}

// heard even where another row was chosen meanwhile (RowActions' onDropped): then the tree is only read again
function dropped(done: Exclude<DropOutcome, { outcome: "failed" }>, key: RowKey): void {
  if (key !== props.row?.key) return emit("changed");
  if (done.outcome === "gone") return gone();
  status.value = sayAnew(status.value, dropWords(done));
  toHeading();
  // no more: out of the address, as a row found gone
  if (done.outcome === "dropped" || done.outcome === "deleted") emit("gone");
  else emit("changed");
}

// heard even where another row was chosen meanwhile (ReviewToggles' onReviewed): then the tree is only read again
// - a value's told in its own words (ValueSection). A review of the node's value moved the node's revision, which
// the answer names: an open draft of its placements goes on from it, where that is the next after the draft's
// (plan M3a L)
function reviewed(done: Exclude<ReviewOutcome, { outcome: "failed" }>, key: HolderKey, words?: string): void {
  const here = key === props.row?.key;
  const node = props.row?.kind === "node" ? props.row.node.id : null;
  const moved = here && done.outcome === "set" ? done.nodes.find((one) => one.id === node)?.revision : undefined;
  if (moved !== undefined) placements.value?.moved(moved);
  if (here && done.outcome === "gone") return gone();
  if (here) status.value = sayAnew(status.value, words ?? reviewWords(done));
  if (here && done.outcome === "closed") toHeading();
  if (done.outcome !== "refused") emit("changed");
}

/** An anchor chosen in the source, into the draft of the statement added or edited; how it went. */
function addAnchor(code: string): AnchorTaking {
  return (creator.value ?? editor.value)?.addAnchor(code) ?? "refused";
}

// the node's own review moved its revision, which it answers as the row's: the placements so too
function ownReviewed(done: Exclude<ReviewOutcome, { outcome: "failed" }>, key: HolderKey): void {
  if (key === props.row?.key && done.outcome === "set" && props.row.kind === "node") placements.value?.moved(done.revision);
  reviewed(done, key);
}

// the page's way to the panel from a row far above it
defineExpose({ addAnchor, focus: toHeading });
</script>

<template>
  <section class="row-panel" :aria-labelledby="headingId">
    <!-- tabindex -1: where the keyboard goes when the row it edited is found gone -->
    <h2 :id="headingId" ref="headingRef" tabindex="-1">
      <bdi>{{ heading }}</bdi>
    </h2>
    <p v-if="reason && !editing && !creating" class="row-panel__closed">{{ reason }}</p>
    <RowCreator
      v-if="creating"
      ref="creator"
      :key="JSON.stringify(creating)"
      :target="creating"
      :form="form"
      :closed-by="tree.editable ? null : tree.closed"
      @created="created"
      @closed="emit('changed')"
      @gone="gone(t('documents.tree.create.parentGone'))"
      @cancel="cancel"
      @dirty="dirty"
    />
    <template v-else-if="row">
      <RowActions
        v-if="tree.editable"
        :key="row.key"
        :row="row"
        :reviewed="tree.reviewable"
        @create="(kind) => emit('create', kind)"
        @dropped="dropped"
      />
      <ReviewToggles v-if="tree.reviewable" :key="row.key" :row="row" :document-id="documentId" :on-reviewed="ownReviewed" />
      <RowEditor
        v-if="editing"
        ref="editor"
        :key="row.key"
        :row="row"
        :form="form"
        :closed-by="tree.editable ? null : tree.closed"
        @saved="emit('changed')"
        @closed="closed"
        @gone="gone"
        @dirty="dirty"
      />
      <ValueSection
        :key="row.key"
        :row="row"
        :form="form"
        :document-id="documentId"
        :editable="editing"
        :reviewable="tree.reviewable"
        :closed-by="tree.editable ? null : tree.closed"
        :on-saved="() => emit('changed')"
        :on-reviewed="reviewed"
        @closed="closed"
        @gone="gone"
        @dirty="(open) => dirty(open, 'values')"
      />
      <NodePlacements
        v-if="row.kind === 'node'"
        ref="placements"
        :key="row.key"
        :row="row"
        :tree="tree"
        :form="form"
        :document-id="documentId"
        :editable="editing"
        :reviewable="tree.reviewable"
        :closed-by="tree.editable ? null : tree.closed"
        :on-saved="() => emit('changed')"
        :on-values-saved="() => emit('changed')"
        :on-reviewed="reviewed"
        @closed="closed"
        @gone="gone"
        @placement-gone="placementGone"
        @dirty="(open) => dirty(open, 'placements')"
      />
      <RowDetail :row="row" :form="form" :fields="!editing" :source="source" :withheld="tree.wording !== 'full'" @show="(page) => emit('show', page)" />
      <RowInterpretation :key="row.key" :row="row" :document-id="documentId" :editable="tree.editable" :reader="reader"
        :on-late="(words) => (status = sayAnew(status, words))" @gone="gone" @lost="emit('lost')" />
    </template>
    <p v-else-if="source">{{ t("documents.tree.detail.none") }}</p>
    <p v-else>{{ t("documents.tree.detail.noneNoSource") }}</p>
    <InterpretationNext v-if="!row && !creating && !reader" :document-id="documentId" :kind="wayKind(documentId)" :after="null" />
    <!-- always in the page, so the first word is read out -->
    <p class="row-panel__status" role="status">{{ status }}</p>
  </section>
</template>

<style scoped>
.row-panel {
  display: grid;
  gap: var(--space-2);
  align-content: start;
}

.row-panel h2,
.row-panel__closed,
.row-panel__status {
  margin: 0;
}

.row-panel__closed {
  color: var(--text-muted);
}
</style>
