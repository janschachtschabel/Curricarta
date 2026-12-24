<script setup lang="ts">
/**
 * The editors' review of concepts (plan M3b H2; backend GET /api/v1/concepts/review): the open proposals of all
 * documents, each concept once (ConceptGroupItem), and below what was decided on this visit with the way back
 * (ConceptDecisions). The list goes on by pages and is read again after each decision (conceptProposals.ts); the
 * address holds where it begins (?ab=<key>), so a reload finds the place. Before the page is left it is asked, once,
 * about what is typed and not saved, a merge still under way and a decision that can still be taken back. For the
 * editors alone: the router keeps others off, and the server refuses them.
 */
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import ConceptDecisions from "@/components/ConceptDecisions.vue";
import ConceptGroupItem from "@/components/ConceptGroupItem.vue";
import ConceptSaid from "@/components/ConceptSaid.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import PartialState from "@/components/PartialState.vue";
import { useConceptDecisions } from "@/conceptDecisions";
import { LIST_ID, useConceptProposals } from "@/conceptProposals";
import { messages, t } from "@/i18n/de";
import { useLeaveGuard } from "@/leaveGuard";

const PLACE_PARAM = "ab";
const KEY = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

const route = useRoute();
const router = useRouter();
const ownRoute = route.name;
const addressed = () => {
  const key = route.query[PLACE_PARAM];
  return typeof key === "string" && KEY.test(key) ? key : null;
};

const list = useConceptProposals(addressed());
const { items, facts, failure, partial, closed, loadingMore, place, begun, further } = list;
const { decisions, said, running, acts } = useConceptDecisions(list);
const saidHeight = ref(0);

// the forms that hold what is not saved
const unsaved = reactive(new Set<string>());
const dirty = computed(() => unsaved.size > 0);
/** Whether a decision can still be taken back: the way back goes with the page. */
const revocable = computed(() => decisions.value.some(({ open }) => open.length > 0));
// left, a merge or its undoing stops partway
const { leaving, answer } = useLeaveGuard(() => dirty.value || revocable.value || running.value.length > 0);
/** Whether something ran as the question was asked; it may end while that is open. */
const ran = ref(false);
watch(leaving, () => (ran.value = running.value.length > 0));
const question = computed(() => {
  const { title, message, decided, confirm, anyway } = messages.conceptReview.leave;
  if (!ran.value) {
    if (!revocable.value) return { title, message, confirm };
    return dirty.value ? { title, message: `${message} ${decided}`, confirm } : { title, message: decided, confirm: anyway };
  }
  const [run] = running.value;
  const words = run ? t(`conceptReview.leave.${run.kind}`, { done: run.done, total: run.total }) : t("conceptReview.leave.ended");
  return { title, message: dirty.value ? `${words} ${message}` : words, confirm: anyway };
});

function holds(form: string, now: boolean): void {
  if (now) unsaved.add(form);
  else unsaved.delete(form);
}

// replace, not push: a further page is no step the way back has to walk
watch(place, (key) => void router.replace({ query: { ...route.query, [PLACE_PARAM]: key ?? undefined } }));
// the navigation's link to this page names no place: from the start, as it says
watch(
  () => route.query,
  () => {
    if (route.name === ownRoute && place.value !== null && addressed() === null) void list.fromStart(dirty.value);
  },
);

onMounted(() => list.reload());
</script>

<template>
  <div class="page concept-review" :style="{ '--said-height': `${saidHeight}px` }">
    <h1>{{ t("conceptReview.heading") }}</h1>
    <p class="concept-review__intro">{{ t("conceptReview.intro") }}</p>
    <p class="concept-review__intro">{{ t("conceptReview.means") }}</p>
    <section class="concept-review__list" :aria-labelledby="LIST_ID">
      <!-- tabindex -1: where the keyboard goes once nothing is left below, or a retry's button went -->
      <h2 :id="LIST_ID" tabindex="-1">{{ t("conceptReview.list.heading") }}</h2>
      <template v-if="items === null">
        <!-- no retry helps an account that is no editor's -->
        <p v-if="failure && closed" class="field__error" role="alert"><NoticeText :notice="failure" /></p>
        <ErrorState v-else-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="list.retry()" />
        <LoadingState v-else :label="t('conceptReview.list.loading')" />
      </template>
      <template v-else>
        <div v-if="begun" class="page-notice page-notice__row">
          <p class="page-notice__text">{{ items.length ? t("conceptReview.list.fromPlace") : t("conceptReview.list.noneFromPlace") }}</p>
          <button type="button" class="btn btn-sm secondary" @click="list.fromStart(dirty)">{{ t("conceptReview.list.fromStart") }}</button>
        </div>
        <EmptyState v-else-if="!items.length" :level="3" :title="t('conceptReview.list.noneTitle')" :body="t('conceptReview.list.noneBody')" />
        <ConceptGroupItem
          v-for="item in items"
          :key="item.key"
          :item="item"
          :facts="facts"
          :acts="acts"
          @dirty="(part, now) => holds(`${part} ${item.key}`, now)"
        />
        <div v-if="items.length" class="concept-review__more">
          <p>{{ t("conceptReview.list.shown", { count: items.length }) }}</p>
          <button v-if="further && !closed" type="button" class="btn secondary" :aria-disabled="loadingMore || undefined" @click="list.more()">
            {{ t("conceptReview.list.more") }}
          </button>
        </div>
      </template>
      <!-- in the page from the start, so a later failure is heard -->
      <PartialState :notice="partial?.notice" :retry="!closed" @retry="partial?.retry()" />
    </section>
    <ConceptDecisions v-if="decisions.length" :decisions="decisions" :facts="facts" :acts="acts" @dirty="holds('decisions', $event)" />
    <ConceptSaid :said="said" :link="decisions.length > 0" @height="saidHeight = $event" />
    <ConfirmDialog
      v-if="leaving"
      :title="question.title"
      :message="question.message"
      :confirm-label="question.confirm"
      :cancel-label="t('conceptReview.leave.cancel')"
      @confirm="answer(true)"
      @cancel="answer(false)"
    />
  </div>
</template>

<style scoped>
.concept-review,
.concept-review__list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
}

.concept-review h1,
.concept-review h2,
.concept-review__intro,
.concept-review__more p {
  margin: 0;
}

.concept-review__intro {
  max-width: var(--reading-width);
}

.concept-review__more {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

/* What the keyboard goes to is scrolled clear of the line at the viewport's end (WCAG 2.4.11), as high as that is. */
.concept-review :deep(*) {
  scroll-margin-block-end: calc(var(--said-height, 0px) + var(--space-1));
}

/* there it stands in the page and covers nothing */
@media (max-height: 479.98px) {
  .concept-review :deep(*) {
    scroll-margin-block-end: var(--space-1);
  }
}
</style>
