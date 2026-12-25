<script setup lang="ts">
/**
 * The concepts a statement, one of its decompositions or a node's title is linked to (plan M3b H1): each by its name
 * - a link to its page - and class, how the concept itself stands, the words that name it, who linked it and its
 * review. Another concept is chosen in place of one, or one added (ConceptPicker), at one place below the list: what
 * was typed there stays while the links are read again. A content the search does not have is proposed there by its
 * label (plan M3d A5), and those the label may mean are offered where it does not name one alone. The area a node lies
 * in is reviewed alone: a rule reads it off the title, and none is chosen by hand. Linked, the keyboard goes to the
 * link; let go, back to the button that opened it.
 */
import { computed, nextTick, ref, useId, watch } from "vue";
import { RouterLink } from "vue-router";

import type { ConceptHit, ConceptLink, LinkHolder } from "@/api";
import { isolate } from "@/bidi";
import AppIcon from "@/components/AppIcon.vue";
import ConceptPicker from "@/components/ConceptPicker.vue";
import InterpretationMarks from "@/components/InterpretationMarks.vue";
import InterpretationReview from "@/components/InterpretationReview.vue";
import NoticeText from "@/components/NoticeText.vue";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { conceptName, foreign, quoted } from "@/interpretationWords";
import type { Notice } from "@/notice";
import { statusOf } from "@/reviewStatus";
import type { Linked, RowActs } from "@/rowInterpretation";

const props = defineProps<{
  links: ConceptLink[];
  holder: LinkHolder;
  /** What the concepts are of, in words, where the page shows several. */
  name?: string;
  documentId: string;
  acts: RowActs;
  /** `edit`: reviewed, chosen and added; `reset`: turned down or taken back, as of an outdated decomposition; `read`: read. */
  mode: "edit" | "reset" | "read";
}>();

const id = useId();
/** The picker open: for the link to replace, or to add one (`null`). */
const picking = ref<{ replaces: string | null; relation: ConceptLink["relation"] } | null>(null);
const busy = ref(false);
const problem = ref<Notice | null>(null);
/** The picker the problem is of: an answer may come once it is closed, or another one open. */
const about = ref<typeof picking.value>(null);
const atPicker = computed(() => picking.value !== null && picking.value === about.value);
/** The concepts the label proposed last may mean. */
const named = ref<ConceptHit[] | null>(null);
/** The link a choice made in part left standing: the problem is told until it is rejected or gone. */
const left = ref<string | null>(null);
watch([() => props.links, left], () => {
  if (!left.value || props.links.some((link) => link.id === left.value && statusOf(link.review_status) !== "rejected")) return;
  left.value = null;
  problem.value = null;
});

const conceptClass = computed(() => (picking.value?.relation === "expresses" ? "competency" : "content"));
/** The link to replace as it stands now; none once it is gone, or where one is added. */
const replaced = computed(() => props.links.find((link) => link.id === picking.value?.replaces));
const openerId = (link: string | null) => `${id}-opener-${link ?? "add"}`;
const isOpen = (link: string | null) => picking.value !== null && picking.value.replaces === link;

function facts({ concept }: ConceptLink): string {
  return t("interpretation.concepts.facts", {
    kind: t(`interpretation.concepts.classes.${concept.concept_class}`),
    state: t(`interpretation.concepts.states.${concept.state}`),
  });
}

const isArea = ({ relation }: ConceptLink) => relation === "inArea";
/** The editors rejected its concept: the link says nothing until it names another; one turned down is done with. */
const isDismissed = ({ concept, review_status }: ConceptLink) => concept.state === "rejected" && statusOf(review_status) !== "rejected";

function forget(): void {
  problem.value = null;
  left.value = null;
}

function pick(link: ConceptLink | null): void {
  forget();
  named.value = null;
  const same = isOpen(link?.id ?? null);
  picking.value = same ? null : { replaces: link?.id ?? null, relation: link?.relation ?? "mentions" };
}

/**
 * Closes the picker, the keyboard to `target`, else to the button that opened it, or the one to add where that went -
 * where it rests nowhere: somebody may have gone on elsewhere.
 */
async function close(target?: string): Promise<void> {
  const from = picking.value?.replaces ?? null;
  picking.value = null;
  await nextTick();
  if (!focusIsFree()) return;
  const places = [target, openerId(from), openerId(null)].map((place) => (place ? document.getElementById(place) : null));
  places.find(Boolean)?.focus();
}

async function choose(hit: ConceptHit): Promise<void> {
  if (busy.value) return;
  // one to this concept already there
  const there = props.links.find((link) => link.concept.id === hit.id);
  await act((replaced) => props.acts.link(props.holder, hit, { replaced, there }));
}

async function propose(label: string): Promise<void> {
  if (busy.value) return;
  named.value = null;
  await act((replaced) => props.acts.propose(props.holder, label, { replaced, links: props.links }));
}

/** Links by `how`, told the link to replace as it stands now, and shows how it went. */
async function act(how: (replaced?: ConceptLink) => Promise<Linked>): Promise<void> {
  const asked = picking.value;
  const old = replaced.value;
  busy.value = true;
  forget();
  const done = await how(old);
  busy.value = false;
  const open = picking.value === asked;
  if (open && done.named) named.value = done.named;
  problem.value = done.problem ?? null;
  about.value = asked;
  if (done.link && done.problem) left.value = old?.id ?? null;
  if (done.link && open) await close(`${id}-${done.link}`);
}
</script>

<template>
  <div class="concept-links">
    <ul v-if="links.length" class="concept-links__list">
      <!-- tabindex -1: where the keyboard goes once the link was chosen -->
      <li v-for="link in links" :id="`${id}-${link.id}`" :key="link.id" class="concept-links__item" tabindex="-1">
        <p>
          <RouterLink class="section-link concept-links__name" :to="{ name: 'concept', params: { id: link.concept.id } }">
            <bdi :lang="foreign(link.concept)">{{ conceptName(link.concept) }}</bdi>
          </RouterLink>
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
            {{ t("interpretation.row.stale") }} <template v-if="!isDismissed(link) && !isArea(link)">{{ t("interpretation.row.staleLink") }}</template>
          </p>
          <p v-if="isDismissed(link) && mode === 'edit'" class="concept-links__fact">{{ isArea(link) ? t("interpretation.concepts.rejectedArea") : t("interpretation.concepts.rejected") }}</p>
          <InterpretationReview
            kind="concept_link"
            :row="link"
            :name="conceptName(link.concept)"
            :at="name"
            :acts="acts"
            :outdated="link.stale || mode === 'reset' || isDismissed(link)"
          />
          <button
            v-if="mode === 'edit' && !isArea(link)"
            :id="openerId(link.id)"
            type="button"
            class="btn btn-sm secondary concept-links__button"
            :aria-label="t('interpretation.concepts.otherNamed', { what: quoted(conceptName(link.concept), name) })"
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
        :instead="replaced && conceptName(replaced.concept)"
        :busy="busy"
        :problem="atPicker ? problem : null"
        :named="named"
        @choose="choose"
        @propose="propose"
        @cancel="forget(), close()"
      />
      <!-- of a choice made in part, or whose picker went -->
      <p v-if="problem && !atPicker" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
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
