<script setup lang="ts">
/**
 * Many curricula completed and checked, then frozen and published, one after the other (plan M4 A2): the editors
 * choose the rows (settlingList.ts), are asked where it matters (settlingQuestions.ts), and follow the pass over them
 * (settlingPass.ts). A freeze cannot be taken back: nothing is chosen beforehand, and the second pass takes only what
 * was chosen after its check. Leaving while a pass runs, or with words not sent, is asked about first; nothing begins
 * while the page asks.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { getToken, type SettlingRow } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import SettlingFilter from "@/components/SettlingFilter.vue";
import SettlingFreeze from "@/components/SettlingFreeze.vue";
import SettlingGroup from "@/components/SettlingGroup.vue";
import SettlingResults from "@/components/SettlingResults.vue";
import SettlingRunning from "@/components/SettlingRunning.vue";
import SettlingTwice from "@/components/SettlingTwice.vue";
import { filtersFromQuery, queryOf, SECTORS } from "@/curriculumFilters";
import { focusIsFree } from "@/focusRescue";
import { messages, t } from "@/i18n/de";
import { useLeaveGuard } from "@/leaveGuard";
import { session } from "@/session";
import type { Pass } from "@/settlingChoice";
import { keepSettling, takeSettling } from "@/settlingKept";
import { STATES, useSettlingList, type SettlingFilters } from "@/settlingList";
import { useSettlingPass } from "@/settlingPass";
import { useSettlingQuestions } from "@/settlingQuestions";
import { useStrayPress } from "@/strayPress";

const SECTIONS = [
  { pass: "check", states: ["gaps", "check_owed", "checking", "violations"] },
  { pass: "freeze", states: ["ready", "frozen"] },
] as const;

const route = useRoute();
const router = useRouter();
const heldFilters = (): SettlingFilters => {
  const { region, sector } = filtersFromQuery(route.query);
  return { region, sector };
};
const filters = ref(heldFilters());

// an ended sign-in takes the page away: the same account finds the result and what it wrote when it is back
const account = session.value?.id;
const before = takeSettling(account);
const list = useSettlingList(() => filters.value, before);
const { totals, iriBase, loaded, loading, failure, status, written, restored } = list;
const pass = useSettlingPass(list, before?.result.value);
const { running, result } = pass;
onBeforeUnmount(() => {
  const { entries, moved, marks, offers } = list;
  if (getToken() === null) keepSettling(account, { entries, moved, marks, offers, result });
});
const { question, start, askPublish, confirm, close } = useSettlingQuestions(list, pass);
const { replaced, stray } = useStrayPress();

const heading = ref<HTMLElement | null>(null);
const results = ref<InstanceType<typeof SettlingResults> | null>(null);
const numbers = computed(() => STATES.filter((state) => totals.value[state] > 0));
const filtered = computed(() => Boolean(filters.value.region || filters.value.sector));
/** Of all that wait for the pass, shown or not. */
const totalOf = (kind: Pass): number => (kind === "check" ? totals.value.gaps + totals.value.check_owed : totals.value.ready);
const countOf = (kind: Pass): number => list.chosenOf(kind).length;

// signed out meanwhile there is nobody to ask, and the way to the sign-in is free
const { leaving, answer } = useLeaveGuard(() => (running.value !== null || written.value > 0) && getToken() !== null);
const leaveText = computed(() =>
  running.value
    ? t("settling.leave.running", { done: running.value.done, total: running.value.total })
    : t("settling.leave.drafts", { count: written.value }),
);
watch(leaving, (asked) => {
  replaced();
  pass.pause(asked);
});
watch(question, replaced);

// replace, not push: a filter's change is no step the way back has to walk
function addressed(): void {
  const { region, sector } = filters.value;
  void router.replace({ query: queryOf({ ...filtersFromQuery({}), region, sector: SECTORS.find((one) => one === sector) ?? "" }) });
}
watch(filters, () => {
  addressed();
  void list.read();
});
const ownRoute = route.name;
watch(
  () => route.query,
  () => {
    if (route.name !== ownRoute) return;
    // the way back goes no filter back while a pass runs: the address says what is shown
    if (running.value) return addressed();
    const held = heldFilters();
    if (held.region !== filters.value.region || held.sector !== filters.value.sector) filters.value = held;
  },
);

// the result stands above the list, out of sight from the button that began the pass: who is still at it, or at a
// button that went with the pass, is taken there
watch(result, async (now) => {
  const atButton = document.activeElement?.closest(".settling__ways, .settling__running") !== null;
  await nextTick();
  if (now && (atButton || focusIsFree())) results.value?.focus();
});

function press(event: MouseEvent, kind: Pass): void {
  if (!stray(event)) start(kind);
}

function answered(left: string[] = []): void {
  if (!stray()) confirm(left);
}

function leave(yes: boolean): void {
  if (!stray()) answer(yes);
}

function chooseAll(kind: Pass): void {
  if (running.value) return;
  const { chosen, doubted, lacking } = list.chooseAll(kind);
  const hidden = totalOf(kind) - chosen - doubted - lacking;
  const left = { doubted, lacking, hidden };
  const words = (["doubted", "lacking", "hidden"] as const).map((why) => (left[why] > 0 ? t(`settling.choose.${why}`, { count: left[why] }) : ""));
  list.say(t("settling.choose.count", { count: chosen }), ...words);
}

function chooseNone(kind: Pass): void {
  if (running.value) return;
  list.chooseNone(kind);
  list.say(t("settling.choose.count", { count: 0 }));
}

async function reload(): Promise<void> {
  if (running.value) return;
  await list.read(t("settling.reloaded"), false);
  await nextTick();
  if (focusIsFree()) heading.value?.focus();
}

async function refresh(row: SettlingRow, said: string): Promise<void> {
  try {
    await list.refresh([row.id]);
    list.say(said);
  } catch {
    // the row stands as it did: the whole list says why it is not read
    await list.read(said);
  }
}

function hideResults(): void {
  result.value = null;
  heading.value?.focus();
}

onMounted(() => list.read());
</script>

<template>
  <div class="page settling">
    <!-- tabindex -1: where the keyboard goes once a button went with what it stood beside -->
    <h1 ref="heading" tabindex="-1">{{ t("settling.heading") }}</h1>
    <p class="settling__lead">{{ t("settling.intro") }}</p>
    <p v-if="loaded && !iriBase" class="page-notice" data-test="no-base"><AppIcon name="warning" /> {{ t("settling.noIriBase") }}</p>
    <p v-if="restored" class="page-notice" data-test="restored"><AppIcon name="document" /> {{ t("settling.restored", { count: restored }) }}</p>
    <SettlingFilter v-model="filters" :locked="running !== null" />
    <LoadingState v-if="!loaded && loading" />
    <ErrorState v-else-if="!loaded && failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="reload" />
    <template v-else-if="loaded">
      <ul v-if="numbers.length" class="settling__numbers" :aria-label="t('settling.numbersLabel')" data-test="numbers">
        <li v-for="state in numbers" :key="state">{{ t(`settling.numbers.${state}`, { count: totals[state] }) }}</li>
      </ul>
      <button type="button" class="btn secondary btn-sm" data-test="reload" :aria-disabled="running !== null || undefined" @click="reload">{{ t("settling.reload") }}</button>
      <SettlingRunning v-if="running" class="settling__running" :running="running" @stop="pass.stop()" />
      <SettlingResults v-if="result" ref="results" :result="result" @close="hideResults" />
      <EmptyState v-if="!numbers.length && filtered" :title="t('settling.noMatchTitle')" :body="t('settling.noMatchBody')" />
      <EmptyState v-else-if="!numbers.length" :title="t('settling.emptyTitle')" :body="t('settling.emptyBody')" />
      <template v-else>
        <section v-for="section in SECTIONS" :key="section.pass" class="settling__section" :aria-labelledby="`settling-${section.pass}`">
          <h2 :id="`settling-${section.pass}`">{{ messages.settling.sections[section.pass] }}</h2>
          <p v-if="!section.states.some((state) => totals[state])">{{ messages.settling.none[section.pass] }}</p>
          <div v-else class="settling__ways">
            <p :id="`settling-${section.pass}-count`">{{ t("settling.choose.ofAll", { count: countOf(section.pass), total: totalOf(section.pass) }) }}</p>
            <button type="button" class="btn secondary btn-sm" :data-test="`all-${section.pass}`" :aria-describedby="`settling-${section.pass}-all`" :aria-disabled="running !== null || undefined" @click="chooseAll(section.pass)">
              {{ t("settling.choose.all") }}
            </button>
            <button type="button" class="btn secondary btn-sm" :data-test="`none-${section.pass}`" :aria-disabled="running !== null || undefined" @click="chooseNone(section.pass)">
              {{ t("settling.choose.nothing") }}
            </button>
            <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
            <button type="button" class="btn primary" :data-test="`start-${section.pass}`" :aria-describedby="`settling-${section.pass}-count`" :aria-disabled="running !== null || !countOf(section.pass) || undefined" @click="press($event, section.pass)">
              {{ t(`settling.start.${section.pass}`, { count: countOf(section.pass) }) }}
            </button>
            <p :id="`settling-${section.pass}-all`" class="field__hint">{{ t("settling.choose.allHint") }}</p>
          </div>
          <template v-for="state in section.states" :key="state">
            <SettlingGroup v-if="totals[state]" :state="state" :list="list" :running="running" @publish="askPublish" @refresh="refresh" />
          </template>
        </section>
      </template>
    </template>
    <!-- always in the page, so their first words are read out -->
    <PartialState :notice="loaded ? failure : null" :retry="failure !== null" @retry="reload" />
    <p class="visually-hidden" role="status" data-test="settling-status">{{ status }}</p>
    <ConfirmDialog
      v-if="leaving"
      :title="t('settling.leave.title')"
      :message="leaveText"
      :confirm-label="t('settling.leave.go')"
      :cancel-label="t('settling.leave.stay')"
      @confirm="leave(true)"
      @cancel="leave(false)"
    />
    <SettlingTwice v-else-if="question?.kind === 'twice'" :groups="question.groups" @answer="answered" @cancel="close" />
    <SettlingFreeze v-else-if="question" :rows="question.rows" :publish="question.kind === 'publish'" @confirm="answered()" @cancel="close" />
  </div>
</template>

<style scoped>
.settling__lead {
  max-width: var(--reading-width);
  margin: 0 0 var(--space-3);
  font-size: var(--step-1);
  color: var(--text-muted);
}

.settling__numbers {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-0) var(--space-3);
  margin: 0 0 var(--space-2);
  padding: 0;
  list-style: none;
}

/* In sight from every row of a long list; not where it would take most of a low window, as at 400 %. */
@media (min-height: 40rem) {
  .settling__running {
    position: sticky;
    inset-block-start: var(--space-1);
    z-index: 1;
  }

  /* what the keyboard goes back to comes to stand below it */
  .settling__running ~ .settling__section :deep(*) {
    scroll-margin-block-start: 14rem;
  }
}

.settling__ways p {
  margin: 0;
}

.settling__section {
  display: grid;
  gap: var(--space-2);
  margin-block-start: var(--space-4);
}

.settling__section h2 {
  margin: 0;
}

.settling__ways {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
}

.settling__ways .field__hint {
  flex-basis: 100%;
}
</style>
