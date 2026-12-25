<script setup lang="ts">
/**
 * One proposal, or one case left open (plan M3c D4): the concept, the entry it may be linked to and what that is to
 * it, and the decision - confirmed, rejected, another entry chosen by hand (AlignmentChoice), or said that none fits,
 * after a question, as nothing takes that back. Refused, it says why and keeps what was chosen; where another entry is
 * the same as the concept already, that one is shown to be rejected (AlignmentRival). A confirmed one stands here only
 * since the present release does not know its entry any more: there is nothing to confirm in it. One rejected, or
 * there no more, stands here while the entry to take its place is not linked yet. The page is told while something
 * chosen is not saved, and while a decision is sent, and when its concept's page is gone to. On that page itself
 * (ConceptAlignmentEditor) a confirmed one stands here as well, whose relation can be changed, and a system nothing was
 * looked up in. What Wikipedia says of the entry stands under that there; in the list, where row after row is decided
 * on by keyboard, its links come after the buttons.
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import type { Alignment, AuthorityEntry } from "@/api";
import type { AlignmentActs } from "@/alignmentDecisions";
import type { RelationFacts } from "@/alignmentList";
import type { AlignmentRefused } from "@/alignmentRefusals";
import { headingId, isEmptied, keyOf, type AlignmentRow } from "@/alignmentRows";
import { EXACT, alignmentMade } from "@/alignmentWords";
import AlignmentChoice from "@/components/AlignmentChoice.vue";
import AlignmentEntry from "@/components/AlignmentEntry.vue";
import AlignmentRelation from "@/components/AlignmentRelation.vue";
import AlignmentRival from "@/components/AlignmentRival.vue";
import AppIcon from "@/components/AppIcon.vue";
import ArticleIntroduction from "@/components/ArticleIntroduction.vue";
import ConceptRefusal from "@/components/ConceptRefusal.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { byPerson, conceptName, quoted } from "@/interpretationWords";
import { REVIEW_TONES, statusOf } from "@/reviewStatus";

const props = withDefaults(
  defineProps<{
    item: AlignmentRow;
    facts: RelationFacts;
    acts: AlignmentActs;
    /** Other entries of the system proposed or set as the same as this concept. */
    twins: string[];
    /** The account decides on nothing (any more). */
    closed: boolean;
    /** One without an alignment is a case a look-up left open: it can be said that no entry fits. */
    closable?: boolean;
    /** It names its concept; not on that one's own page, where the system tells the rows apart. */
    named?: boolean;
    /** The system's data are not loaded: no entry can be searched. */
    unloaded?: boolean;
  }>(),
  { closable: true, named: true },
);
const emit = defineEmits<{ choosing: [now: boolean]; sending: [now: boolean]; unsure: [now: boolean]; followed: [] }>();

const heading = computed(() => headingId(keyOf(props.item)));
const alignment = computed(() => props.item.alignment);
const status = computed(() => (alignment.value ? (statusOf(alignment.value.review_status) ?? "proposed") : null));
/** The relation chosen here; it stays when the list is read again. */
const chosen = ref<string | null>(null);
const relation = computed({
  get: () => chosen.value ?? alignment.value?.relation ?? "",
  set: (iri) => (chosen.value = iri),
});
const choosing = ref(false);
const asking = ref(false);
const busy = ref(false);
const refused = ref<AlignmentRefused | null>(null);
const attempt = ref(0);
const submit = ref<HTMLElement | null>(null);
const opener = ref<HTMLElement | null>(null);
const choice = ref<InstanceType<typeof AlignmentChoice> | null>(null);

const deciding = computed(() => !props.closed && !choosing.value);
const entryTitle = computed(() => {
  if (props.item.withdrawn) return t("alignments.item.withdrawn");
  if (status.value === "rejected") return t("alignments.item.rejected");
  return status.value === "confirmed" ? t("alignments.item.linked") : t("alignments.item.proposed");
});
const emptied = computed(() => isEmptied(props.item));
const confirmable = computed(() => deciding.value && !emptied.value && status.value === "proposed");
/** Its relation can be changed by itself. */
const relatable = computed(() => deciding.value && !emptied.value && status.value === "confirmed" && !props.item.target_gone);
const related = computed(() => (confirmable.value || relatable.value) && relation.value !== alignment.value?.relation);
const planned = computed(() => (choosing.value ? choice.value?.relation : relation.value));
const twinNames = computed(() => (planned.value === EXACT ? props.twins.map((name) => quoted(name)).join(", ") : ""));

/** Whether the last decision was saved is not known; a relation confirmed with it is no longer merely chosen. */
const unsure = computed(() => !props.closed && refused.value?.again !== undefined);
const unsaved = computed(() => !props.closed && (choosing.value || (related.value && !unsure.value)));
watch(unsaved, (now) => emit("choosing", now));
watch(busy, (now) => emit("sending", now));
watch(unsure, (now) => emit("unsure", now));
onBeforeUnmount(() => {
  emit("choosing", false);
  emit("sending", false);
  emit("unsure", false);
});

/** Whether it went through. The keyboard, where what it rested on went, goes to the heading. */
async function act(todo: () => Promise<AlignmentRefused | null>): Promise<boolean> {
  if (busy.value) return false;
  busy.value = true;
  refused.value = await todo();
  attempt.value += 1;
  busy.value = false;
  await nextTick();
  if (focusIsFree()) document.getElementById(heading.value)?.focus();
  return refused.value === null;
}

/** What was chosen is saved once its decision went through, also where that is found out later: the row may stay. */
function savedUnless(answer: AlignmentRefused | null): AlignmentRefused | null {
  const again = answer?.again;
  if (!answer) {
    choosing.value = false;
    chosen.value = null;
  }
  return answer && again ? { ...answer, again: async () => savedUnless(await again()) } : answer;
}

const confirm = (row: Alignment) => act(async () => savedUnless(await props.acts.confirm(props.item, row, relation.value)));
const relate = (row: Alignment) => act(async () => savedUnless(await props.acts.relate(props.item, row, relation.value)));
const reject = (row: Alignment) => act(() => props.acts.reject(props.item, row));
const link = (entry: AuthorityEntry, as: string) => act(async () => savedUnless(await props.acts.set(props.item, entry, as)));

/** The router takes the press, and not the browser for another tab. */
function follow(event: MouseEvent): void {
  if (event.defaultPrevented) emit("followed");
}

async function close(): Promise<void> {
  asking.value = false;
  await nextTick();
  await act(() => props.acts.close(props.item));
}

/** What stood in the way is gone: back to the button of the decision it stopped. */
async function rejectRival(rival: Alignment, at: string): Promise<void> {
  if (!(await act(() => props.acts.reject(props.item, rival, at)))) return;
  if (choosing.value) choice.value?.focusSubmit();
  else submit.value?.focus();
}

async function letGo(): Promise<void> {
  choosing.value = false;
  refused.value = null;
  await nextTick();
  opener.value?.focus();
}
</script>

<template>
  <article class="card alignment-item" :aria-labelledby="heading">
    <!-- tabindex -1: where the keyboard goes once the row before is decided on -->
    <h3 v-if="!named" :id="heading" tabindex="-1">
      {{ t(`alignments.systems.${item.system}`) }}
      <!-- two entries of a system: their buttons are named by this -->
      <bdi v-if="alignment" class="visually-hidden">{{ alignment.target.label }}</bdi>
    </h3>
    <h3 v-else :id="heading" tabindex="-1">
      <!-- an occupation is no concept: it has no page -->
      <bdi v-if="item.concept.concept_class === 'occupation'">{{ conceptName(item.concept) }}</bdi>
      <RouterLink v-else class="section-link" :to="{ name: 'concept', params: { id: item.concept.id } }" @click="follow">
        <bdi>{{ conceptName(item.concept) }}</bdi>
      </RouterLink>
      <span class="alignment-item__kind">
        {{ t(`interpretation.concepts.classes.${item.concept.concept_class}`) }} · {{ t(`alignments.systems.${item.system}`) }}
      </span>
    </h3>
    <p v-if="named && item.concept.definition" class="alignment-item__text"><bdi>{{ item.concept.definition }}</bdi></p>
    <template v-if="alignment && status">
      <h4>{{ entryTitle }}</h4>
      <AlignmentEntry
        :system="item.system"
        :iri="alignment.target.iri"
        :label="alignment.target.label"
        :version="alignment.target.version"
        :description="item.description"
        :introduction="named ? null : item.introduction"
        :relation="relation"
      />
      <p class="alignment-item__marks">
        <span v-if="!item.withdrawn" class="status-badge alignment-item__badge" :class="REVIEW_TONES[status]">
          <AppIcon v-if="!byPerson(alignment)" name="machine" /> {{ alignmentMade(alignment) }}
        </span>
        <span v-if="item.target_gone" class="status-badge warning alignment-item__badge">
          <AppIcon name="warning" /> {{ t("alignments.item.gone") }}
        </span>
        <span v-if="alignment.confidence">
          {{ t("interpretation.marks.confidence", { level: t(`interpretation.marks.levels.${alignment.confidence}`) }) }}
        </span>
      </p>
      <p v-if="item.target_gone && !emptied" class="alignment-item__text">{{ t("alignments.item.goneHint") }}</p>
      <AlignmentRelation v-if="confirmable || relatable" v-model="relation" :facts="facts" :heading="heading" />
      <p v-else>{{ t("alignments.item.relation") }}: {{ facts.labels[alignment.relation] ?? alignment.relation }}</p>
    </template>
    <p v-else class="alignment-item__text">{{ closable ? t("alignments.item.open") : t("conceptPage.notLinked") }}</p>
    <p v-if="unloaded && !closed" class="alignment-item__text">
      {{ t("alignments.item.notLoaded", { system: t(`alignments.systems.${item.system}`) }) }}
    </p>
    <AlignmentChoice
      v-if="choosing && !closed"
      ref="choice"
      :system="item.system"
      :concept-class="item.concept.concept_class"
      :facts="facts"
      :heading="heading"
      :busy="busy"
      @link="link"
      @cancel="letGo"
    />
    <p v-if="!closed && twinNames" class="alignment-item__text">
      <AppIcon name="warning" /> {{ t("alignments.item.twins", { names: twinNames }) }} {{ t("alignments.item.oneExact") }}
    </p>
    <!-- each named with the concept: a long list holds many buttons that say the same -->
    <div v-if="deciding" class="alignment-item__actions">
      <template v-if="alignment">
        <button
          v-if="confirmable"
          :id="`${heading}-confirm`"
          ref="submit"
          type="button"
          class="btn btn-sm primary"
          :aria-disabled="busy || undefined"
          :aria-labelledby="`${heading}-confirm ${heading}`"
          @click="confirm(alignment)"
        >
          {{ t("alignments.item.confirm") }}
        </button>
        <button
          v-if="relatable && related"
          :id="`${heading}-relate`"
          ref="submit"
          type="button"
          class="btn btn-sm primary"
          :aria-disabled="busy || undefined"
          :aria-labelledby="`${heading}-relate ${heading}`"
          @click="relate(alignment)"
        >
          {{ t("alignments.item.relate") }}
        </button>
        <button
          v-if="!emptied"
          :id="`${heading}-reject`"
          type="button"
          class="btn btn-sm secondary"
          :aria-disabled="busy || undefined"
          :aria-labelledby="`${heading}-reject ${heading}`"
          @click="reject(alignment)"
        >
          {{ t("alignments.item.reject") }}
        </button>
      </template>
      <button
        v-if="!unloaded"
        :id="`${heading}-choose`"
        ref="opener"
        type="button"
        class="btn btn-sm secondary"
        :aria-disabled="busy || undefined"
        :aria-labelledby="`${heading}-choose ${heading}`"
        @click="!busy && (choosing = true)"
      >
        {{ alignment ? t("alignments.item.other") : t("alignments.item.choose") }}
      </button>
      <button
        v-if="!alignment && closable"
        :id="`${heading}-none`"
        type="button"
        class="btn btn-sm secondary"
        :aria-disabled="busy || undefined"
        :aria-labelledby="`${heading}-none ${heading}`"
        @click="!busy && (asking = true)"
      >
        {{ t("alignments.item.noneFits") }}
      </button>
    </div>
    <ConceptRefusal
      v-if="refused"
      :refused="refused"
      :attempt="attempt"
      :busy="busy"
      @again="act(async () => (await refused?.again?.()) ?? null)"
    />
    <!-- before the rival: that one's heading and entry are not what it is about -->
    <ArticleIntroduction v-if="named && item.introduction" :introduction="item.introduction" :relation="relation" />
    <AlignmentRival
      v-if="refused?.rival && !closed"
      :key="attempt"
      :rival="refused.rival"
      :system="item.system"
      :heading="heading"
      :busy="busy"
      @reject="rejectRival"
    />
    <ConfirmDialog
      v-if="asking"
      :title="t('alignments.close.title')"
      :message="t('alignments.close.message', { name: conceptName(item.concept), system: t(`alignments.systems.${item.system}`) })"
      :confirm-label="t('alignments.close.confirm')"
      @confirm="close"
      @cancel="asking = false"
    />
  </article>
</template>

<style scoped>
.alignment-item {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-1);
  justify-items: start;
  min-inline-size: 0;
  overflow-wrap: anywhere;
}

.alignment-item h3,
.alignment-item h4,
.alignment-item p {
  margin: 0;
}

.alignment-item__kind {
  display: block;
  color: var(--text-muted);
  font-size: var(--step--1);
  font-weight: 400;
}

.alignment-item__text {
  max-inline-size: var(--reading-width);
}

.alignment-item__marks,
.alignment-item__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
}

/* A sentence, not a word: it wraps where the page is narrow. */
.alignment-item__badge {
  white-space: normal;
}
</style>
