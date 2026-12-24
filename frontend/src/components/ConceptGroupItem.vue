<script setup lang="ts">
/**
 * One concept proposed, by one document or by many (plan M3b H2): what it is and where, and the decision on it -
 * confirmed under the fields as they are - closed, until asked for or needed -, turned down, or merged into a confirmed one. Where the same is confirmed
 * already, merging into that comes first. A competency goes nowhere before its content is confirmed: the way there
 * stands in place of the button. Refused, it says why and where to go on (conceptRefusals.ts), and keeps what was
 * typed and the ways it opened until one led on. What others brought in since is shown before anything is decided.
 */
import { computed, nextTick, ref, useId } from "vue";

import { isolate } from "@/bidi";
import ConceptContentWay from "@/components/ConceptContentWay.vue";
import ConceptExisting from "@/components/ConceptExisting.vue";
import ConceptFieldset from "@/components/ConceptFieldset.vue";
import ConceptGroupFacts from "@/components/ConceptGroupFacts.vue";
import ConceptMergeForm from "@/components/ConceptMergeForm.vue";
import ConceptNews from "@/components/ConceptNews.vue";
import ConceptPassages from "@/components/ConceptPassages.vue";
import ConceptProgress from "@/components/ConceptProgress.vue";
import ConceptRefusal from "@/components/ConceptRefusal.vue";
import { namedOf, type ConceptActs } from "@/conceptDecisions";
import { fieldsOf, useConceptDraft } from "@/conceptDraft";
import { useNews } from "@/conceptNews";
import { headingId, type Listed, type ProposalFacts } from "@/conceptProposals";
import { afterLooking, type ConceptTarget, type Refused } from "@/conceptRefusals";
import type { Run } from "@/conceptRuns";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";

const props = defineProps<{ item: Listed; facts: ProposalFacts; acts: ConceptActs }>();
const emit = defineEmits<{ dirty: [part: "fields" | "editor", dirty: boolean] }>();

const id = useId();
const submit = ref<HTMLElement | null>(null);
const toggle = ref<HTMLElement | null>(null);
const merging = ref(false);
/** Whether the fields show; what was typed stays without. */
const open = ref(false);
const busy = ref(false);
/** The merge, while it goes on. */
const run = ref<Run | null>(null);
const mergeForm = ref<InstanceType<typeof ConceptMergeForm> | null>(null);
const refused = ref<Refused | null>(null);
const attempt = ref(0);
/** The concept a refusal said is there already, and whether a qualifier would tell this one apart. */
const twin = ref<{ id: string; ways: ("merge" | "qualify")[] } | null>(null);

const group = computed(() => props.item.group);
const heading = computed(() => headingId(props.item.key));
const first = computed(() => group.value.proposals[0]);
const { draft, dirty, faults, status, ready, atField } = useConceptDraft(
  id,
  () => fieldsOf(group.value),
  submit,
  (now) => emit("dirty", "fields", now),
  () => (open.value = true),
);

const contentOpen = computed(() => {
  const { content } = group.value;
  return content && content.state !== "confirmed" ? content : null;
});
const contentRejected = computed(() => contentOpen.value?.state === "rejected");
const confirmable = computed(() => !contentOpen.value && !(group.value.confirmed && group.value.concept_class === "competency"));

// what others brought in: before it was shown, no press decides
const { unread, look, lookFirst } = useNews(() => props.item.news, `${id}-news`);

function waysOf({ code, concepts }: Refused): typeof twin.value {
  if (code === "concept_exists") return { id: concepts[0], ways: ["merge", "qualify"] };
  return code === "competency_exists" ? { id: concepts[0], ways: ["merge"] } : null;
}

async function act(todo: () => Promise<Refused | null>): Promise<void> {
  if (busy.value) return;
  busy.value = true;
  const answer = await todo();
  const stopped = run.value?.stopped && !answer;
  busy.value = false;
  run.value = null;
  attempt.value += 1;
  const placed = answer !== null && atField(answer);
  refused.value = placed ? null : answer;
  if (!answer || placed || answer.target) twin.value = null;
  else twin.value = waysOf(answer) ?? twin.value;
  if (answer?.target) mergeForm.value?.anew();
  // the list read again for a refusal: that says so, and what came is shown with it
  if (answer?.reread) look();
  if (stopped && merging.value) return letGo();
  await nextTick();
  if (!placed && focusIsFree()) document.getElementById(heading.value)?.focus();
}

/** A decision on the entry, once it is known what became of the one before, and what that look brought in was shown. */
function decide(todo: () => Promise<Refused | null>): void {
  void act(() => afterLooking(refused.value, async (looked) => (lookFirst() ? looked : todo())));
}

function confirm(): void {
  if (!busy.value && !lookFirst() && ready()) decide(() => props.acts.confirm(props.item, draft.value));
}

function reject(): void {
  if (!busy.value && !lookFirst()) decide(() => props.acts.reject(props.item));
}

function merge(target: ConceptTarget): void {
  if (busy.value || lookFirst()) return;
  decide(() => props.acts.merge(group.value.proposals, namedOf(props.item), target, { item: props.item, begun: (now) => (run.value = now) }));
}

/** Stops a merge that goes on, else lets go of the choice. */
function cancel(): void {
  if (run.value) run.value.stopped = true;
  else void letGo();
}

/** The content's own entry; one turned down is opened again first. */
function toContent(): void {
  const content = contentOpen.value;
  if (!content) return;
  void act(async () => (contentRejected.value ? props.acts.reopen(content) : (await props.acts.find(content.id), null)));
}

async function toQualifier(): Promise<void> {
  open.value = true;
  await nextTick();
  document.getElementById(`${id}-qualifier`)?.focus();
}

async function letGo(): Promise<void> {
  merging.value = false;
  await nextTick();
  toggle.value?.focus();
}
</script>

<template>
  <article class="proposal" :aria-labelledby="heading">
    <ConceptGroupFacts :group="group" :heading="heading" :labels="facts.labels" />
    <ConceptNews :id="`${id}-news`" :news="item.news" :unread="unread" />
    <ConceptPassages
      :label="group.label"
      :heading="heading"
      :proposals="group.proposals"
      :news="item.news"
      :news-open="!unread"
      :facts="facts"
      :acts="acts"
      @dirty="emit('dirty', 'editor', $event)"
    />
    <ConceptContentWay v-if="contentOpen" :rejected="contentRejected" :heading="heading" :busy="busy" @go="toContent" />
    <div v-if="group.confirmed" class="page-notice page-notice__row">
      <p class="page-notice__text">
        {{ t("conceptReview.item.exists") }} <bdi :lang="foreign(group.confirmed)">{{ conceptName(group.confirmed) }}</bdi>
      </p>
      <button type="button" class="btn btn-sm primary" :aria-disabled="busy || undefined" @click="merge(group.confirmed)">
        {{ t("conceptReview.item.mergeInto", { name: isolate(conceptName(group.confirmed)) }) }}
      </button>
    </div>
    <form class="proposal__form" :aria-labelledby="heading" novalidate @submit.prevent="confirmable && confirm()">
      <!-- each named with the concept: a long list holds many buttons that say the same -->
      <div class="proposal__actions">
        <button
          v-if="confirmable"
          :id="`${id}-confirm`"
          ref="submit"
          type="submit"
          class="btn"
          :class="group.confirmed ? 'secondary' : 'primary'"
          :aria-disabled="busy || undefined"
          :aria-labelledby="`${id}-confirm ${heading}`"
        >
          {{ group.confirmed ? t("conceptReview.item.confirmApart") : t("conceptReview.item.confirm") }}
        </button>
        <button
          :id="`${id}-reject`"
          type="button"
          class="btn secondary"
          :aria-disabled="busy || undefined"
          :aria-labelledby="`${id}-reject ${heading}`"
          @click="reject"
        >
          {{ t("conceptReview.item.reject") }}
        </button>
        <button
          v-if="group.concept_class !== 'area'"
          :id="`${id}-merge`"
          ref="toggle"
          type="button"
          class="btn secondary"
          :aria-expanded="merging"
          :aria-labelledby="`${id}-merge ${heading}`"
          @click="merging = !merging"
        >
          {{ group.confirmed ? t("conceptReview.item.mergeOther") : t("conceptReview.item.merge") }}
        </button>
        <!-- what was typed stays within reach where confirming went meanwhile -->
        <button
          v-if="confirmable || dirty"
          :id="`${id}-open`"
          type="button"
          class="btn secondary"
          :aria-expanded="open"
          :aria-labelledby="`${id}-open ${heading}`"
          :aria-describedby="dirty && !open ? `${id}-typed` : undefined"
          @click="open = !open"
        >
          {{ t("conceptReview.fields.open") }}
        </button>
        <span v-if="dirty && !open" :id="`${id}-typed`" class="status-badge info">{{ t("conceptReview.fields.typed") }}</span>
      </div>
      <div v-if="open && (confirmable || dirty)" class="proposal__fields">
        <p v-if="group.confirmed && confirmable" class="field__hint">{{ t("conceptReview.item.existsOther") }}</p>
        <ConceptFieldset v-model="draft" :prefix="id" :concept-class="group.concept_class" :language="first.language" :facts="facts" :faults="faults" />
      </div>
    </form>
    <ConceptMergeForm v-if="merging && group.concept_class !== 'area'" ref="mergeForm" :concept-class="group.concept_class" :busy="busy" @merge="merge" @cancel="cancel" />
    <ConceptProgress :run="run" />
    <!-- merged without the form, whose own button would stop it -->
    <button v-if="run && run.total > 1 && !merging" type="button" class="btn btn-sm secondary" @click="cancel">{{ t("conceptReview.merge.cancel") }}</button>
    <ConceptRefusal v-if="refused" :refused="refused" :attempt="attempt" :busy="busy" @again="refused.again && act(refused.again)" />
    <ConceptExisting v-if="twin" :key="twin.id" :concept-id="twin.id" :ways="twin.ways" :busy="busy" @merge="merge" @qualify="toQualifier" />
    <p class="visually-hidden" role="status">{{ status }}</p>
  </article>
</template>

<style scoped>
.proposal {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  min-inline-size: 0;
  padding-block: var(--space-2);
  border-block-start: 1px solid var(--border);
}

.proposal p {
  margin: 0;
  overflow-wrap: anywhere;
}

.proposal__form {
  justify-self: stretch;
  min-inline-size: 0;
}

.proposal__fields {
  max-inline-size: var(--reading-width);
  margin-block-start: var(--space-2);
}

.proposal__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
}
</style>
