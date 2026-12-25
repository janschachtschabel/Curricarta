<script setup lang="ts">
/**
 * The occupations one specification of a document trains for (plan M3c F2; DocumentOccupation): each by its name and
 * code, the document's words for it - to who is no editor these alone -, how it is reviewed and what it is linked with
 * in ESCO. The editors confirm and reject one, take that back, and choose another in its place or one more, by its
 * name (OccupationPicker) or among those the text leaves open. Decided, the keyboard goes to the occupation; let go,
 * to the button that opened the search.
 */
import { computed, nextTick, ref, useId } from "vue";

import type { OccupationLink, OccupationName, ReviewStatus, TrainedSpecification } from "@/api";
import { isolate } from "@/bidi";
import AlignmentEntry from "@/components/AlignmentEntry.vue";
import ConceptRefusal from "@/components/ConceptRefusal.vue";
import InterpretationMarks from "@/components/InterpretationMarks.vue";
import OccupationPicker from "@/components/OccupationPicker.vue";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import type { OccupationActs, OccupationRefused } from "@/occupationDecisions";
import { statusOf } from "@/reviewStatus";

const props = defineProps<{
  specification: TrainedSpecification;
  /** The document has several: each is named. */
  named: boolean;
  /** The names in question where its text does not say which occupation. */
  open: OccupationName[];
  /** The account decides; `choosable`: there is a directory to choose from, too. */
  editable: boolean;
  choosable: boolean;
  busy: boolean;
  problem: OccupationRefused | null;
  /** The document's words are not told: an occupation without them goes by its code. */
  withheld?: boolean;
  acts: OccupationActs;
}>();

const id = useId();
const titleId = `${id}-title`;
/** The search open: for the link to replace, or for one more (`null`). */
const picking = ref<{ replaces: string | null } | null>(null);
const refused = computed(() => (props.problem?.specification === props.specification.id ? props.problem : null));
const standing = computed(() => props.specification.links.some((link) => statusOf(link.review_status) !== "rejected"));

/** The link to replace while it stands; gone or rejected meanwhile, the choice is for one more. */
const replaced = computed(() => {
  const link = props.specification.links.find((one) => one.id === picking.value?.replaces);
  return link && statusOf(link.review_status) !== "rejected" ? link.id : null;
});

const linkId = (link: string) => `${id}-${link}`;
const openerId = (link: string | null) => `${id}-opener-${link ?? "more"}`;
const isOpen = (link: string | null) => picking.value !== null && replaced.value === link;
/** What a button is named by: its own words, the occupation, and the specification where there are several. */
const namedBy = (...parts: string[]) => [...parts, ...(props.named ? [titleId] : [])].join(" ");

const inText = (words: string) => t("interpretation.concepts.mention", { words: isolate(words) });
const releaseOf = ({ occupation }: OccupationLink) => t("occupations.release", { code: occupation.code, version: occupation.version });
/** Only its code is told: the document's words, which would name it, are withheld. */
const byCode = ({ occupation, mention_text }: OccupationLink) => Boolean(props.withheld) && occupation.name === null && !mention_text;
/** What it is called: by the directory where that is told, else by the document's words. */
function nameOf(link: OccupationLink): string {
  if (byCode(link)) return t("occupations.byCode", { code: link.occupation.code, version: link.occupation.version });
  return link.occupation.name ?? (link.mention_text ? inText(link.mention_text) : t("occupations.unnamed"));
}

/** The decisions a link's standing leaves. */
function offered(link: OccupationLink): { status: ReviewStatus; words: string }[] {
  const status = statusOf(link.review_status) ?? "proposed";
  return [
    { status: "confirmed" as const, words: t("occupations.confirm") },
    { status: "rejected" as const, words: t("occupations.reject") },
    { status: "proposed" as const, words: t("occupations.takeBack") },
  ].filter((one) => one.status !== status);
}

/** The keyboard, where what it rested on went, to this place. */
async function goTo(place: string): Promise<void> {
  await nextTick();
  if (focusIsFree()) document.getElementById(place)?.focus();
}

/** How the last decision ends, with the link where it went through: also once it is looked for again. */
let end: (link: string | null) => Promise<void> = async () => {};

async function review(link: OccupationLink, status: ReviewStatus): Promise<void> {
  if (props.busy) return; // another's end stays
  end = () => goTo(linkId(link.id));
  await end(await props.acts.review(props.specification, link, status));
}

async function choose(name: OccupationName): Promise<void> {
  end = (link) => {
    if (link !== null) picking.value = null;
    return goTo(link === null ? openerId(replaced.value) : linkId(link));
  };
  await end(await props.acts.choose(props.specification, name, replaced.value));
}

async function lookAgain(): Promise<void> {
  await end((await refused.value?.again?.()) ?? null);
}

function pick(replaces: string | null): void {
  props.acts.forget();
  picking.value = isOpen(replaces) ? null : { replaces };
}

/** Back to the button that opened it, or the one for one more where that went. */
async function letGo(): Promise<void> {
  const from = openerId(replaced.value);
  picking.value = null;
  props.acts.forget();
  await nextTick();
  document.getElementById(from)?.focus();
}
</script>

<template>
  <div class="trained">
    <h3 v-if="named" :id="titleId"><bdi>{{ specification.title }}</bdi></h3>
    <p v-if="!specification.links.length" class="trained__fact">{{ t("occupations.noLink") }}</p>
    <ul v-else class="trained__list">
      <!-- tabindex -1: where the keyboard goes once it was decided on -->
      <li v-for="link in specification.links" :id="linkId(link.id)" :key="link.id" class="trained__item" tabindex="-1" data-test="occupation">
        <p>
          <bdi :id="`${linkId(link.id)}-name`" class="trained__name">{{ nameOf(link) }}</bdi>
          <span v-if="!byCode(link)" class="trained__fact">{{ releaseOf(link) }}</span>
        </p>
        <p v-if="link.occupation.name !== null && link.mention_text" class="trained__fact">
          {{ inText(link.mention_text) }}
        </p>
        <InterpretationMarks :row="link" />
        <template v-if="link.alignments.length">
          <p class="trained__fact">{{ t("occupations.linkedWith") }}</p>
          <AlignmentEntry
            v-for="one in link.alignments"
            :key="one.id"
            :system="one.system"
            :iri="one.target.iri"
            :label="one.target.label"
            :version="one.target.version"
          />
        </template>
        <div v-if="editable" class="trained__actions">
          <!-- aria-disabled, not disabled: a button keeps the keyboard while the decision is sent -->
          <button
            v-for="{ status, words } in offered(link)"
            :id="`${linkId(link.id)}-${status}`"
            :key="status"
            type="button"
            class="btn btn-sm secondary"
            :aria-disabled="busy || undefined"
            :aria-labelledby="namedBy(`${linkId(link.id)}-${status}`, `${linkId(link.id)}-name`)"
            @click="review(link, status)"
          >
            {{ words }}
          </button>
          <button
            v-if="choosable && statusOf(link.review_status) !== 'rejected'"
            :id="openerId(link.id)"
            type="button"
            class="btn btn-sm secondary"
            :aria-expanded="isOpen(link.id) ? 'true' : 'false'"
            :aria-labelledby="namedBy(openerId(link.id), `${linkId(link.id)}-name`)"
            @click="pick(link.id)"
          >
            {{ t("occupations.other") }}
          </button>
        </div>
      </li>
    </ul>
    <template v-if="choosable">
      <template v-if="open.length">
        <p :id="`${id}-open`">{{ t("occupations.open") }}</p>
        <ul class="trained__names" :aria-labelledby="`${id}-open`">
          <li v-for="(one, at) in open" :key="`${one.code} ${one.name}`">
            <button
              :id="`${id}-open-${at}`"
              type="button"
              class="btn btn-sm secondary"
              :aria-disabled="busy || undefined"
              :aria-labelledby="namedBy(`${id}-open-${at}`)"
              @click="choose(one)"
            >
              {{ t("occupations.nameAndCode", { name: isolate(one.name), code: one.code }) }}
            </button>
          </li>
        </ul>
      </template>
      <button
        :id="openerId(null)"
        type="button"
        class="btn btn-sm secondary trained__more"
        :aria-expanded="isOpen(null) ? 'true' : 'false'"
        :aria-labelledby="namedBy(openerId(null))"
        @click="pick(null)"
      >
        {{ standing ? t("occupations.oneMore") : t("occupations.choose") }}
      </button>
      <OccupationPicker v-if="picking" :key="picking.replaces ?? 'more'" :busy="busy" @choose="choose" @cancel="letGo" />
    </template>
    <ConceptRefusal v-if="refused" :refused="refused.refused" :attempt="refused.attempt" :busy="busy" @again="lookAgain()" />
  </div>
</template>

<style scoped>
.trained,
.trained__item {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
}

.trained p,
.trained h3 {
  margin: 0;
  overflow-wrap: anywhere;
}

.trained__list,
.trained__names {
  display: grid;
  gap: var(--space-2);
  min-inline-size: 0;
  margin: 0;
  padding: 0;
  list-style: none;
}

.trained__name {
  margin-inline-end: var(--space-1);
  font-weight: 600;
}

.trained__fact {
  color: var(--text-muted);
  font-size: var(--step--1);
}

.trained__actions,
.trained__names {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}

/* A long name wraps in its button rather than widen the page. */
.trained__names .btn {
  max-inline-size: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
}

.trained__more {
  justify-self: start;
}
</style>
