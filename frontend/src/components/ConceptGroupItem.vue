<script setup lang="ts">
/**
 * One concept proposed, by one document or by many (plan M3b H2): what it is and where, and the decision on it -
 * confirmed under the fields as they are, turned down, or merged into a confirmed one. Where the same is confirmed
 * already, merging into that comes first. A competency goes nowhere before its content is confirmed: the way there
 * stands in place of the button. Refused, it says why and where to go on, what was typed kept (conceptDecisions.ts).
 */
import { computed, nextTick, ref, useId } from "vue";

import { isolate } from "@/bidi";
import AppIcon from "@/components/AppIcon.vue";
import ConceptExisting from "@/components/ConceptExisting.vue";
import ConceptFieldset from "@/components/ConceptFieldset.vue";
import ConceptGroupFacts from "@/components/ConceptGroupFacts.vue";
import ConceptMergeForm from "@/components/ConceptMergeForm.vue";
import ConceptPassages from "@/components/ConceptPassages.vue";
import NoticeText from "@/components/NoticeText.vue";
import { namedOf, type ConceptActs, type ConceptTarget, type Refused } from "@/conceptDecisions";
import { useConceptDraft } from "@/conceptDraft";
import { headingId, type Listed, type ProposalFacts } from "@/conceptProposals";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";

const props = defineProps<{ item: Listed; facts: ProposalFacts; acts: ConceptActs }>();
const emit = defineEmits<{ dirty: [part: "fields" | "editor", dirty: boolean] }>();

const id = useId();
const submit = ref<HTMLElement | null>(null);
const toggle = ref<HTMLElement | null>(null);
const merging = ref(false);
const busy = ref(false);
/** How many proposals are merged so far, while that goes on. */
const step = ref<number | null>(null);
const refused = ref<Refused | null>(null);

const group = computed(() => props.item.group);
const heading = computed(() => headingId(props.item.key));
const first = computed(() => group.value.proposals[0]);
const { draft, dirty, faults, status, ready, atField } = useConceptDraft(
  id,
  () => ({ label: group.value.label, qualifier: first.value.qualifier, granularity: first.value.granularity }),
  submit,
  (now) => emit("dirty", "fields", now),
);

const contentOpen = computed(() => {
  const { content } = group.value;
  return content && content.state !== "confirmed" ? content : null;
});
const contentRejected = computed(() => contentOpen.value?.state === "rejected");
const confirmable = computed(() => !contentOpen.value && !(group.value.confirmed && group.value.concept_class === "competency"));
/** The concept a refusal says is there already, and whether a qualifier would tell this one apart. */
const twin = computed(() => {
  const { code, concepts = [] } = refused.value ?? {};
  if (code === "concept_exists") return { id: concepts[0], ways: ["merge" as const, "qualify" as const] };
  return code === "competency_exists" ? { id: concepts[0], ways: ["merge" as const] } : null;
});

async function run(act: () => Promise<Refused | null>): Promise<void> {
  if (busy.value) return;
  busy.value = true;
  refused.value = null;
  const answer = await act();
  if (answer && !atField(answer)) refused.value = answer;
  busy.value = false;
  step.value = null;
}

function confirm(): void {
  if (!busy.value && ready()) void run(() => props.acts.confirm(props.item, draft.value));
}

const merge = (target: ConceptTarget) =>
  run(() => props.acts.merge(group.value.proposals, namedOf(props.item), target, { item: props.item, step: (done) => (step.value = done) }));

/** The content's own entry; one turned down is opened again first. */
function toContent(): void {
  const content = contentOpen.value;
  if (!content) return;
  void run(async () => (contentRejected.value ? props.acts.reopen(content) : (await props.acts.find(content.id), null)));
}

function toQualifier(): void {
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
    <ConceptPassages :label="group.label" :proposals="group.proposals" :facts="facts" :acts="acts" @dirty="emit('dirty', 'editor', $event)" />
    <div v-if="contentOpen" class="page-notice page-notice__row">
      <p class="page-notice__text">{{ contentRejected ? t("conceptReview.item.contentRejected") : t("conceptReview.item.contentOpen") }}</p>
      <button type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" @click="toContent">
        {{ contentRejected ? t("conceptReview.item.reopenContent") : t("conceptReview.item.toContent") }}
      </button>
    </div>
    <div v-if="group.confirmed" class="page-notice page-notice__row">
      <p class="page-notice__text">
        {{ t("conceptReview.item.exists") }} <bdi :lang="foreign(group.confirmed)">{{ conceptName(group.confirmed) }}</bdi>
      </p>
      <button type="button" class="btn btn-sm primary" :aria-disabled="busy || undefined" @click="merge(group.confirmed)">
        {{ t("conceptReview.item.mergeInto", { name: isolate(conceptName(group.confirmed)) }) }}
      </button>
    </div>
    <!-- what was typed stays in sight where its button went meanwhile -->
    <form v-if="confirmable || dirty" class="proposal__form" :aria-labelledby="heading" novalidate @submit.prevent="confirm">
      <p v-if="group.confirmed && confirmable" class="field__hint">{{ t("conceptReview.item.existsOther") }}</p>
      <ConceptFieldset v-model="draft" :prefix="id" :concept-class="group.concept_class" :language="first.language" :facts="facts" :faults="faults" />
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
    </form>
    <div class="proposal__actions">
      <!-- named with the concept: a long list holds many buttons that say the same -->
      <button
        :id="`${id}-reject`"
        type="button"
        class="btn secondary"
        :aria-disabled="busy || undefined"
        :aria-labelledby="`${id}-reject ${heading}`"
        @click="run(() => acts.reject(item))"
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
    </div>
    <ConceptMergeForm v-if="merging && group.concept_class !== 'area'" :concept-class="group.concept_class" :busy="busy" @merge="merge" @cancel="letGo" />
    <p v-if="step !== null && group.proposals.length > 1">
      {{ t("conceptReview.item.merging", { done: step, total: group.proposals.length }) }}
    </p>
    <p v-if="refused" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="refused.notice" /></p>
    <ConceptExisting v-if="twin" :key="twin.id" :concept-id="twin.id" :ways="twin.ways" :busy="busy" @merge="merge" @qualify="toQualifier" />
    <p class="visually-hidden" role="status">{{ status }}</p>
  </article>
</template>

<style scoped>
.proposal {
  display: grid;
  gap: var(--space-2);
  justify-items: start;
  min-inline-size: 0;
  padding-block: var(--space-3);
  border-block-start: 1px solid var(--border);
}

.proposal p {
  margin: 0;
  overflow-wrap: anywhere;
}

.proposal__form {
  justify-self: stretch;
  min-inline-size: 0;
  max-inline-size: var(--reading-width);
}

.proposal__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}
</style>
