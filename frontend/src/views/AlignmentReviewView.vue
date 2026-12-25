<script setup lang="ts">
/**
 * The editors' review of alignments (plan M3c D4; backend app/api/alignments.py, alignment_decisions.py): the run that
 * looks entries up (AlignmentRun), what waits for a decision (AlignmentItem), below it what was decided on this visit
 * with the way back, and where the data come from. One region says what happened (ConceptSaid), with the last
 * decision's way back beside it. What there is to do is counted on opening, after a decision and at a run's end: every
 * alignment is read for it. Before the page is left it is asked, once, about an entry or a relation chosen and not
 * saved, a decision being sent, one not known to be saved and one that can still be taken back: a confirmed alignment is
 * shown nowhere else.
 * For the editors alone: the router keeps others off, and the server refuses them.
 */
import { computed, onMounted, ref, shallowRef, watch } from "vue";

import { getAlignmentCounts, type AlignmentCounts, type AlignmentReviewItem } from "@/api";
import { decisionId, useAlignmentDecisions, type AlignmentDecision } from "@/alignmentDecisions";
import { LIST_ID, keyOf, useAlignmentList } from "@/alignmentList";
import { EXACT } from "@/alignmentWords";
import { statusOf } from "@/reviewStatus";
import AlignmentDecisions from "@/components/AlignmentDecisions.vue";
import AlignmentItem from "@/components/AlignmentItem.vue";
import AlignmentRun from "@/components/AlignmentRun.vue";
import ConceptSaid from "@/components/ConceptSaid.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import PartialState from "@/components/PartialState.vue";
import { t } from "@/i18n/de";
import { useLeaveGuard } from "@/leaveGuard";
import { failureNotice, type Notice } from "@/notice";
import { useUnsavedParts } from "@/unsavedParts";

const list = useAlignmentList();
const { items, facts, failure, partial, closed, loadingMore, further } = list;
const { decisions, said, revocable, paired, say, acts } = useAlignmentDecisions(list, () => void recount());
const saidHeight = ref(0);
const counts = shallowRef<AlignmentCounts[] | null>(null);
const countsFailure = ref<Notice | null>(null);
let counted = 0;

/** What the list holds, in words, of each kind there is. */
const waiting = computed(() => {
  const sum = (of: "unreviewed" | "open" | "target_gone") => (counts.value ?? []).reduce((total, one) => total + one[of], 0);
  const [unreviewed, open, gone] = [sum("unreviewed"), sum("open"), sum("target_gone")];
  return [
    ...(unreviewed ? [t("alignments.list.unreviewed", { count: unreviewed })] : []),
    ...(open ? [t("alignments.list.open", { count: open })] : []),
    ...(gone ? [t("alignments.list.targetGone", { count: gone })] : []),
  ];
});

const { dirty: chosen, holds: holdsChoice } = useUnsavedParts();
const { dirty: sending, holds: holdsSending } = useUnsavedParts();
const { dirty: unsure, holds: holdsUnsure } = useUnsavedParts();
const undoable = computed(() => !closed.value && decisions.value.some(({ back }) => back !== null));
const { leaving, answer } = useLeaveGuard(() => chosen.value || sending.value || unsure.value || undoable.value);
/** As things stood when it was asked: a sending may end while the question is open. */
const question = ref({ message: "", confirm: "" });
watch(leaving, (asks) => {
  if (!asks) return;
  const parts = [
    ...(sending.value ? [t("alignments.leave.sending")] : []),
    ...(unsure.value ? [t("alignments.leave.unknown")] : []),
    ...(chosen.value ? [t("alignments.leave.chosen")] : []),
    ...(undoable.value ? [t("alignments.leave.decided")] : []),
  ];
  question.value = { message: parts.join(" "), confirm: chosen.value ? t("conceptReview.leave.confirm") : t("conceptReview.leave.anyway") };
});

/** Numbers that may be old go where none came. */
async function recount(): Promise<void> {
  const mine = ++counted;
  try {
    const now = await getAlignmentCounts();
    if (mine !== counted) return;
    counts.value = now;
    countsFailure.value = null;
  } catch (error) {
    if (mine !== counted) return;
    counts.value = null;
    countsFailure.value = failureNotice(error, t("alignments.run.countsFailed"));
  }
}

function readAgain(): void {
  void list.reload();
  void recount();
}

/** Not taken back, the page says why at the decision, which may be far off: the keyboard goes there. */
async function undo(decision: AlignmentDecision): Promise<void> {
  await acts.undo(decision);
  if (decision.problem) document.getElementById(decisionId(decision))?.focus();
}

/** The other entries of the system that are to be the same as the concept: only one can. */
function twinsOf(item: AlignmentReviewItem): string[] {
  return (items.value ?? []).flatMap((other) => {
    const { alignment, concept, system } = other;
    const beside = keyOf(other) !== keyOf(item) && concept.id === item.concept.id && system === item.system;
    const exact = alignment?.relation === EXACT && statusOf(alignment.review_status) !== "rejected";
    return beside && exact ? [alignment.target.label] : [];
  });
}

onMounted(readAgain);
</script>

<template>
  <div class="page alignment-review" :style="{ '--said-height': `${saidHeight}px` }">
    <h1>{{ t("alignments.heading") }}</h1>
    <p class="alignment-review__text">{{ t("alignments.intro") }}</p>
    <p class="alignment-review__text">{{ t("alignments.means") }}</p>
    <AlignmentRun v-if="!closed" :counts="counts" :counts-failure="countsFailure" @say="say" @ended="readAgain" @recount="recount" />
    <section class="alignment-review__list" :aria-labelledby="LIST_ID">
      <!-- tabindex -1: where the keyboard goes once nothing is left below, or a retry's button went -->
      <h2 :id="LIST_ID" tabindex="-1">{{ t("alignments.list.heading") }}</h2>
      <ul v-if="!closed && waiting.length" class="alignment-review__text" data-test="alignments-waiting">
        <li v-for="line in waiting" :key="line">{{ line }}</li>
      </ul>
      <template v-if="items === null">
        <!-- no retry helps an account that is no editor's -->
        <p v-if="failure && closed" class="field__error" role="alert"><NoticeText :notice="failure" /></p>
        <ErrorState v-else-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="list.retry()" />
        <LoadingState v-else :label="t('alignments.list.loading')" />
      </template>
      <template v-else>
        <EmptyState v-if="!items.length" :level="3" :title="t('alignments.list.noneTitle')" :body="t('alignments.list.noneBody')" />
        <AlignmentItem
          v-for="item in items"
          :key="keyOf(item)"
          :item="item"
          :facts="facts"
          :acts="acts"
          :twins="twinsOf(item)"
          :closed="closed"
          @choosing="holdsChoice(keyOf(item), $event)"
          @sending="holdsSending(keyOf(item), $event)"
          @unsure="holdsUnsure(keyOf(item), $event)"
        />
        <div v-if="items.length" class="alignment-review__more">
          <p>{{ t("alignments.list.shown", { count: items.length }) }}</p>
          <button v-if="further && !closed" type="button" class="btn secondary" :aria-disabled="loadingMore || undefined" @click="list.more()">
            {{ t("alignments.list.more") }}
          </button>
        </div>
      </template>
      <!-- in the page from the start, so a later failure is heard -->
      <PartialState :notice="partial?.notice" :retry="!closed" @retry="partial?.retry()" />
    </section>
    <AlignmentDecisions v-if="decisions.length" :decisions="decisions" :acts="acts" :closed="closed" />
    <section class="alignment-review__sources" aria-labelledby="alignment-sources" data-test="alignment-sources">
      <h2 id="alignment-sources">{{ t("alignments.sources.heading") }}</h2>
      <p>
        {{ t("alignments.sources.esco") }} <span lang="en">{{ t("alignments.sources.escoNotice") }}</span>
      </p>
      <p>{{ t("alignments.sources.gnd") }}</p>
      <p>{{ t("alignments.sources.wikidata") }}</p>
      <p>{{ t("alignments.sources.kldb") }}</p>
    </section>
    <ConceptSaid :said="said" :link="false" @height="saidHeight = $event">
      <button
        v-if="revocable && !closed"
        id="alignment-said-undo"
        type="button"
        class="btn btn-sm secondary"
        :aria-disabled="revocable.busy || undefined"
        :aria-labelledby="`alignment-said-undo ${decisionId(revocable)}`"
        @click="undo(revocable)"
      >
        {{ t("alignments.decisions.undo") }}
      </button>
      <a v-if="decisions.length" class="section-link" href="#alignment-decisions">{{ paired ? t("alignments.decisions.showBoth") : t("alignments.decisions.show") }}</a>
    </ConceptSaid>
    <ConfirmDialog
      v-if="leaving"
      :title="t('conceptReview.leave.title')"
      :message="question.message"
      :confirm-label="question.confirm"
      :cancel-label="t('conceptReview.leave.cancel')"
      @confirm="answer(true)"
      @cancel="answer(false)"
    />
  </div>
</template>

<style scoped>
.alignment-review,
.alignment-review__list,
.alignment-review__sources {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
}

.alignment-review__sources {
  gap: var(--space-1);
}

.alignment-review h1,
.alignment-review h2,
.alignment-review__text,
.alignment-review__sources p,
.alignment-review__more p {
  margin: 0;
}

.alignment-review__text,
.alignment-review__sources p {
  max-inline-size: var(--reading-width);
}

.alignment-review__more {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

/* What the keyboard goes to is scrolled clear of the line at the viewport's end (WCAG 2.4.11), as high as that is. */
.alignment-review :deep(*) {
  scroll-margin-block-end: calc(var(--said-height, 0px) + var(--space-1));
}

/* there it stands in the page and covers nothing */
@media (max-height: 479.98px) {
  .alignment-review :deep(*) {
    scroll-margin-block-end: var(--space-1);
  }
}
</style>
