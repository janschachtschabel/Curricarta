<script setup lang="ts">
/**
 * One curriculum of the editors' list (plan M4 A2; SettlingView.vue): what is known of it and what is going to be sent
 * for it, what is to be looked at first, and its box. The box can be reached where the row cannot be chosen, and says
 * why; a row with violations, one being checked and a frozen one have none. What it lacks is written in it
 * (SettlingForm), its subject and grades are corrected in it (DocumentFacetsForm). While a pass runs (`locked`) nothing is
 * changed.
 */
import { computed, nextTick, ref, useId } from "vue";

import type { SettlingRow, SettlingWork } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import DocumentFacetsForm from "@/components/DocumentFacetsForm.vue";
import SettlingForm from "@/components/SettlingForm.vue";
import SettlingLink from "@/components/SettlingLink.vue";
import { workWords } from "@/documentMeta";
import { messages, t } from "@/i18n/de";
import { word } from "@/registerWords";
import type { ChangedPart } from "@/settlingChanges";
import { passOf } from "@/settlingChoice";
import { lacks, lacksWork, openParts, type SettlingDraft, type SettlingWritten } from "@/settlingDraft";
import { doubtTexts, facetText, missingText, movedText, spokenTitle, titleOf } from "@/settlingWords";

const props = defineProps<{
  row: SettlingRow;
  draft: SettlingDraft;
  /** What of the draft is the editor's, and not as proposed. */
  written?: SettlingWritten;
  /** Its number among those of its state. */
  place?: number;
  /** What else is to be looked at first (settlingChosen.ts). */
  notes?: string[];
  /** A work there is, which the row's new one would double. */
  offered?: SettlingWork | null;
  chosen: boolean;
  mayChoose: boolean;
  iriBase: boolean;
  /** What changed since it was chosen, where it is so no more for that. */
  moved: ChangedPart[] | null;
  /** In the pass that runs. */
  turn: "queued" | "working" | null;
  locked: boolean;
}>();
const emit = defineEmits<{
  choose: [yes: boolean];
  draft: [changes: SettlingWritten];
  reset: [];
  publish: [];
  /** To be read again; what is to be said with it. */
  refresh: [said: string];
}>();

const id = useId();
const open = ref<"form" | "facets" | null>(null);
const editButton = ref<HTMLElement | null>(null);
const facetsButton = ref<HTMLElement | null>(null);

const pass = computed(() => passOf(props.row));
const whereabouts = computed(() =>
  [props.place ? t("settling.row.place", { place: props.place }) : "", props.row.regions.map((code) => word(messages.sources.countries, code)).join(", "), word(messages.documents.sectors, props.row.sector)]
    .filter(Boolean)
    .join(" · "),
);
/** Why it cannot be chosen; nothing where it can. */
const why = computed(() => {
  if (props.mayChoose || !pass.value) return "";
  if (pass.value === "freeze") return props.iriBase ? "" : t("settling.choose.noBase");
  const parts = openParts(props.row, props.draft).map((part) => ({ ...messages.settling.missing, ...messages.settling.open })[part]);
  return parts.length ? t("settling.choose.open", { parts: parts.join(", ") }) : "";
});

const asSent = (part: keyof SettlingDraft, value: string): string => (props.written?.[part] !== undefined ? value : t("settling.row.proposed", { value }));
const workText = computed(() => {
  const { row, draft } = props;
  if (!lacksWork(row)) return row.work ? workWords(row.work) : t("settling.row.noWork");
  if (draft.work.kind === "none") return t("settling.row.openValue");
  if (draft.work.kind === "known") return asSent("work", workWords({ ...draft.work.work, id: draft.work.work.id ?? "", iri: null }));
  return t("settling.row.newWork", { work: workWords({ ...draft.work, id: "", iri: null }) });
});
function namedText(part: "issuer" | "edition"): string {
  if (!lacks(props.row, part)) return props.row[part] ?? t("settling.row.openValue");
  const value = props.draft[part].trim();
  return value ? asSent(part, value) : t("settling.row.openValue");
}
const looked = computed(() => {
  const { looked_at, all } = props.row.statements;
  return all ? t("settling.row.looked", { looked: looked_at, all }) : t("settling.row.noStatements");
});
const facts = computed(() => [
  { name: t("settling.row.work"), value: workText.value },
  { name: t("settling.row.issuer"), value: namedText("issuer") },
  { name: t("settling.row.edition"), value: namedText("edition") },
  { name: t("settling.row.facets"), value: props.row.facets.map(facetText).join("; ") || t("settling.row.noFacets") },
  ...(props.row.revision > 1 ? [{ name: t("settling.row.revision"), value: String(props.row.revision) }] : []),
  { name: t("settling.row.rights"), value: messages.sources.rights[props.row.rights_status] },
  { name: t("settling.row.statements"), value: looked.value },
  ...(props.row.violations ? [{ name: t("settling.row.violations"), value: String(props.row.violations) }] : []),
]);
const doubts = computed(() => [...doubtTexts(props.row, props.written?.work), ...(props.notes ?? [])]);

/** Held back only where nothing may be chosen: the browser puts back what was held back once the row is drawn anew. */
function press(event: Event): void {
  if (props.mayChoose && !props.locked) emit("choose", !props.chosen);
  else event.preventDefault();
}

function toggle(which: "form" | "facets"): void {
  if (!props.locked) open.value = open.value === which ? null : which;
}

async function close(): Promise<void> {
  const button = open.value === "form" ? editButton.value : facetsButton.value;
  open.value = null;
  await nextTick();
  button?.focus();
}

function publish(): void {
  if (!props.locked) emit("publish");
}
</script>

<template>
  <li class="settling-row" :class="{ 'settling-row--chosen': chosen }">
    <div class="settling-row__head">
      <!-- aria-disabled, not disabled: it stays to be reached, and says why -->
      <input
        v-if="pass"
        type="checkbox"
        data-test="choose"
        :checked="chosen"
        :aria-label="t('settling.choose.one', { title: spokenTitle(row) })"
        :aria-disabled="!mayChoose || locked || undefined"
        :aria-describedby="why ? `${id}-why` : undefined"
        @click="press"
      />
      <div>
        <h4>
          <SettlingLink :id="row.id">{{ titleOf(row) }}</SettlingLink>
        </h4>
        <p class="settling-row__place">{{ whereabouts }}</p>
      </div>
    </div>
    <p v-if="turn" class="settling-row__turn">
      <template v-if="turn === 'working'">{{ t("settling.row.working") }}</template>
      <template v-else>{{ t("settling.row.queued") }}</template>
    </p>
    <p v-if="moved" class="settling-row__note"><AppIcon name="warning" /> <span>{{ movedText(moved) }}</span></p>
    <p v-if="row.state === 'gaps'">{{ missingText(row.missing) }}</p>
    <ul v-if="doubts.length" class="settling-row__doubts">
      <li v-for="doubt in doubts" :key="doubt" class="settling-row__note"><AppIcon name="warning" /> <span>{{ doubt }}</span></li>
    </ul>
    <dl class="settling-row__facts">
      <div v-for="{ name, value } in facts" :key="name">
        <dt>{{ name }}</dt>
        <dd><bdi>{{ value }}</bdi></dd>
      </div>
    </dl>
    <p v-if="why" :id="`${id}-why`" class="field__hint">{{ why }}</p>
    <div class="settling-row__ways">
      <button v-if="row.state === 'gaps'" ref="editButton" type="button" class="btn secondary btn-sm" :aria-label="t('settling.row.editOf', { title: spokenTitle(row) })" :aria-expanded="open === 'form'" :aria-disabled="locked || undefined" @click="toggle('form')">
        {{ t("settling.row.edit") }}
      </button>
      <button v-if="row.facets.length" ref="facetsButton" type="button" class="btn secondary btn-sm" :aria-label="t('settling.row.facetsOf', { title: spokenTitle(row) })" :aria-expanded="open === 'facets'" :aria-disabled="locked || undefined" @click="toggle('facets')">
        {{ t("settling.row.facetsEdit") }}
      </button>
      <button v-if="row.state === 'frozen'" type="button" class="btn secondary btn-sm" data-test="publish" :aria-label="t('settling.publish.buttonOf', { title: spokenTitle(row) })" :aria-disabled="locked || undefined" @click="publish">
        {{ t("settling.publish.button") }}
      </button>
    </div>
    <SettlingForm v-if="open === 'form' && row.state === 'gaps' && !locked" :row="row" :draft="draft" :offered="offered" @draft="emit('draft', $event)" @reset="emit('reset')" @close="close" />
    <div v-if="open === 'facets' && !locked" class="settling-row__facets">
      <p class="field__hint">{{ t("facets.hint") }} {{ t("settling.row.facetsAtOnce") }}</p>
      <DocumentFacetsForm
        v-for="(facet, at) in row.facets"
        :key="facet.specification_id"
        :document-id="row.id"
        :facets="facet"
        :number="row.facets.length > 1 ? at + 1 : null"
        @saved="emit('refresh', t('facets.saved'))"
        @stale="emit('refresh', '')"
      />
      <button type="button" class="btn link" @click="close">{{ t("settling.row.facetsClose") }}</button>
    </div>
  </li>
</template>

<style scoped>
.settling-row {
  display: grid;
  gap: var(--space-1);
  padding: var(--space-2);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  overflow-wrap: anywhere;
}

/* beside the ticked box, which says it without colour */
.settling-row--chosen {
  background: var(--surface-subtle);
  border-color: var(--focus);
}

.settling-row p,
.settling-row h4,
.settling-row__facts,
.settling-row__facts dd {
  margin: 0;
}

.settling-row h4 {
  font-size: 1rem;
}

.settling-row h4 a {
  display: inline-block;
  max-inline-size: 100%;
  min-height: 24px;
  /* a heading breaks words more gently, and its link would keep the longest whole */
  overflow-wrap: anywhere;
}

.settling-row__head {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--space-1);
}

.settling-row__head > div:only-child {
  grid-column: 1 / -1;
}

/* WCAG 2.5.8: 24px at least; the rule for every input would stretch it. */
.settling-row__head input[type="checkbox"] {
  inline-size: 1.5rem;
  block-size: 1.5rem;
  min-height: 0;
  margin: 0;
  padding: 0;
}

.settling-row__head input[aria-disabled="true"] {
  opacity: 0.6;
  cursor: not-allowed;
}

.settling-row__place {
  color: var(--text-muted);
  font-size: var(--step--1);
}

.settling-row__turn {
  font-weight: 600;
}

.settling-row__doubts {
  display: grid;
  gap: var(--space-0);
  margin: 0;
  padding: 0;
  list-style: none;
}

.settling-row__note {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--space-1);
  max-width: var(--reading-width);
}

.settling-row__facts {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(16rem, 100%), 1fr));
  gap: var(--space-0) var(--space-3);
}

.settling-row__facts dt {
  color: var(--text-muted);
  font-size: var(--step--1);
}

.settling-row__ways {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.settling-row__facets {
  display: grid;
  gap: var(--space-2);
  justify-items: start;
}
</style>
