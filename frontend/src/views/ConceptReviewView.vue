<script setup lang="ts">
/**
 * The editors' review of concepts (plan M3b H2; backend GET /api/v1/concepts/review): the open proposals of all
 * documents, each concept once (ConceptGroupItem), and below what was decided on this visit with the way back
 * (ConceptDecisions). The list goes on by pages and is read again after each decision (conceptProposals.ts); the
 * address holds where it begins (?ab=<key>), so a reload finds the place. Something typed and not saved is asked
 * about before the page is left. For the editors alone: the router keeps others off, and the server refuses them.
 */
import { computed, onMounted, reactive, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import ConceptDecisions from "@/components/ConceptDecisions.vue";
import ConceptGroupItem from "@/components/ConceptGroupItem.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import PartialState from "@/components/PartialState.vue";
import { useConceptDecisions } from "@/conceptDecisions";
import { LIST_ID, useConceptProposals } from "@/conceptProposals";
import { t } from "@/i18n/de";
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
const { decisions, said, acts } = useConceptDecisions(list);

// the forms that hold what is not saved
const unsaved = reactive(new Set<string>());
const dirty = computed(() => unsaved.size > 0);
const { leaving, answer } = useLeaveGuard(dirty);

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
  <div class="page concept-review">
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
          <button v-if="further" type="button" class="btn secondary" :aria-disabled="loadingMore || undefined" @click="list.more()">
            {{ t("conceptReview.list.more") }}
          </button>
        </div>
      </template>
      <!-- in the page from the start, so a later failure is heard -->
      <PartialState :notice="partial?.notice" :retry="!closed" @retry="partial?.retry()" />
    </section>
    <ConceptDecisions v-if="decisions.length" :decisions="decisions" :facts="facts" :acts="acts" @dirty="holds('decisions', $event)" />
    <!-- in the page from the start, so the first decision is heard; in sight wherever the list stands -->
    <div class="concept-review__said" :class="{ 'concept-review__said--shown': said }">
      <p role="status" data-test="said">{{ said }}</p>
      <a v-if="decisions.length" class="section-link" href="#concept-decisions">{{ t("conceptReview.said.toDecisions") }}</a>
    </div>
    <ConfirmDialog
      v-if="leaving"
      :title="t('conceptReview.leave.title')"
      :message="t('conceptReview.leave.message')"
      :confirm-label="t('conceptReview.leave.confirm')"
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
.concept-review__more p,
.concept-review__said p {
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

/* What a decision did, at the viewport's end: its entry went from the list, and the way back stands below it. */
.concept-review__said--shown {
  position: sticky;
  inset-block-end: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0 var(--space-2);
  padding: var(--space-1) var(--space-2);
  border-block-start: 1px solid var(--border);
  background: var(--surface);
  overflow-wrap: anywhere;
}

/* The room of that line: what the keyboard goes to is scrolled clear of it (WCAG 2.4.11). */
.concept-review :deep(*) {
  scroll-margin-block-end: 7rem;
}
</style>
