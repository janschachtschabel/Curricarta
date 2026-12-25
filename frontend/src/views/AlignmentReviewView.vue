<script setup lang="ts">
/**
 * The editors' review of alignments (plan M3c D4; backend app/api/alignments.py, alignment_decisions.py): the run that
 * looks entries up (AlignmentRun), what waits for a decision (AlignmentItem), below it what was decided on this visit
 * with the way back, and where the data come from. One region says what happened (AlignmentSaid), with the last
 * decision's way back beside it. What there is to do is counted on opening, after a decision and at a run's end: every
 * alignment is read for it. Before the page is left it is asked, once, about an entry or a relation chosen and not
 * saved, a decision being sent, one not known to be saved and one that can still be taken back: the way back goes with
 * the page. Later a concept's link can be changed on its own page alone, an occupation's nowhere. The address holds
 * where the list begins and the system it is of (alignmentPlace.ts), so a reload finds both; it is replaced, not left,
 * and asks nothing. Back from a concept's page the row it was gone to from is in sight again.
 * For the editors alone: the router keeps others off, and the server refuses them.
 */
import { computed, onMounted, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { getAlignmentCounts, type AlignmentCounts, type AlignmentSystem } from "@/api";
import { useAlignmentDecisions } from "@/alignmentDecisions";
import { useAlignmentLeave } from "@/alignmentLeave";
import { LIST_ID, useAlignmentList } from "@/alignmentList";
import { NONE_LEFT, forgetLeft, leaveBy, leftBy, placeOf, withPlace } from "@/alignmentPlace";
import { keyOf, twinsOf } from "@/alignmentRows";
import AlignmentDecisions from "@/components/AlignmentDecisions.vue";
import AlignmentFilter from "@/components/AlignmentFilter.vue";
import AlignmentItem from "@/components/AlignmentItem.vue";
import AlignmentRun from "@/components/AlignmentRun.vue";
import AlignmentSaid from "@/components/AlignmentSaid.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import EscoNotice from "@/components/EscoNotice.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import PartialState from "@/components/PartialState.vue";
import { t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";

const route = useRoute();
const router = useRouter();
const ownRoute = route.name;
const addressed = placeOf(route.query);

const list = useAlignmentList(addressed.key, addressed.system, () => shut.value !== null, leftBy(router.options.history.state, addressed.system));
const { items, facts, failure, partial, closed, loadingMore, system, place, begun, further } = list;
const { decisions, said, revocable, paired, say, acts } = useAlignmentDecisions(list, () => void recount());
const saidHeight = ref(0);
const counts = shallowRef<AlignmentCounts[] | null>(null);
const countsFailure = ref<Notice | null>(null);
let counted = 0;

/** What the list holds, in words, of each kind there is. */
const waiting = computed(() => {
  const listed = (counts.value ?? []).filter((one) => system.value === null || one.system === system.value);
  const sum = (of: "unreviewed" | "open" | "target_gone") => listed.reduce((total, one) => total + one[of], 0);
  const [unreviewed, open, gone] = [sum("unreviewed"), sum("open"), sum("target_gone")];
  return [
    ...(unreviewed ? [t("alignments.list.unreviewed", { count: unreviewed })] : []),
    ...(open ? [t("alignments.list.open", { count: open })] : []),
    ...(gone ? [t("alignments.list.targetGone", { count: gone })] : []),
  ];
});

const undoable = computed(() => !closed.value && decisions.value.some(({ back }) => back !== null));
const { chosen, sending, unsure, holdsChoice, holdsSending, holdsUnsure, leaving, question, answer } = useAlignmentLeave({ undoable: () => undoable.value });

/** Why no other system can be chosen: what a row holds, or waits for, would go with it. */
const shut = computed(() => {
  if (sending.value) return t("alignments.filter.sending");
  if (unsure.value) return t("alignments.filter.unknown");
  return chosen.value ? t("alignments.filter.chosen") : null;
});

// replace, not push: a further page or another system is no step the way back has to walk. The row left by was of the
// list as it was before
const writeAddress = () => void router.replace({ query: withPlace(route.query, { key: place.value, system: system.value }), state: NONE_LEFT });
watch([place, system], writeAddress);
watch(() => decisions.value.length, forgetLeft);
// a link to this page - the navigation's names the start of all systems -, or the way back or on; the address written
// here names what the list has already
watch([() => route.query.ab, () => route.query.system], () => {
  if (route.name !== ownRoute || closed.value) return;
  const named = placeOf(route.query);
  const same = named.system === system.value;
  if (same && named.key === place.value) return;
  if (shut.value !== null) {
    // the start alone can be gone to with what is chosen
    if (named.key === null && place.value !== null) void list.fromStart();
    writeAddress();
  } else if (same && named.key === null) void list.fromStart();
  else void change(named.system, named.key);
});

/** What came of the last change of system, read out: the rows appear without a word. */
const outcome = ref("");
let changed = 0;

async function change(other: AlignmentSystem | null, key: string | null = null): Promise<void> {
  const mine = ++changed;
  outcome.value = "";
  const read = await list.choose(other, key);
  // overtaken by a later change, which has its own word; or not read, which is said at the list
  if (mine !== changed || !read) return;
  const words = { system: other ? t(`alignments.systems.${other}`) : t("alignments.filter.all") };
  const count = items.value?.length ?? 0;
  if (count) outcome.value = t("alignments.filter.shown", { ...words, count });
  else outcome.value = key ? t("alignments.list.noneFromPlace") : t("alignments.filter.none", words);
}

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
      <AlignmentFilter v-if="!closed" :model-value="system" :shut="shut" :outcome="outcome" @update:model-value="change($event)" />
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
        <div v-if="begun" class="page-notice page-notice__row">
          <p class="page-notice__text">{{ items.length ? t("alignments.list.fromPlace") : t("alignments.list.noneFromPlace") }}</p>
          <button v-if="!closed" type="button" class="btn btn-sm secondary" @click="list.fromStart()">{{ t("alignments.list.fromStart") }}</button>
        </div>
        <EmptyState
          v-else-if="!items.length"
          :level="3"
          :title="t('alignments.list.noneTitle')"
          :body="system ? t('alignments.list.noneOfSystem', { system: t(`alignments.systems.${system}`) }) : t('alignments.list.noneBody')"
        />
        <AlignmentItem
          v-for="item in items"
          :key="keyOf(item)"
          :item="item"
          :facts="facts"
          :acts="acts"
          :twins="twinsOf(item, items)"
          :closed="closed"
          @followed="leaveBy(list.leftBy(keyOf(item)))"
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
    <AlignmentDecisions v-if="decisions.length" :decisions="decisions" :labels="facts.labels" :acts="acts" :closed="closed" />
    <section class="alignment-review__sources" aria-labelledby="alignment-sources" data-test="alignment-sources">
      <h2 id="alignment-sources">{{ t("alignments.sources.heading") }}</h2>
      <EscoNotice />
      <p>{{ t("alignments.sources.gnd") }}</p>
      <p>{{ t("alignments.sources.wikidata") }}</p>
      <p>{{ t("alignments.sources.kldb") }}</p>
    </section>
    <AlignmentSaid
      :said="said"
      :revocable="revocable"
      :paired="paired"
      :link="decisions.length > 0"
      :acts="acts"
      :closed="closed"
      @height="saidHeight = $event"
    />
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
