<script setup lang="ts">
/**
 * What a batch costs, and the consent to it (plan M4v B5): the figures of what is still to be read, in weighted
 * tokens, how many sources are paid for once more, and - for the account that pays, in a batch ready or held - the
 * cap and the button that releases the costs. No form: Enter in the field is no consent. The cap begins at what
 * suffices in the unfavourable case, at most at what the account has left; it counts over the batch's whole life, so
 * what was spent is in both. What is sent along is what stands here. Figures that changed take no press meant for
 * those before: none of a double click, no key held down, none for a moment.
 */
import { computed, ref, watch } from "vue";

import type { BatchDetail, BatchRelease } from "@/api";
import { figuresText, heldTokensText, isOver, refusedFor, shareText } from "@/batchCosts";
import { capOf, capText, priceText, tokensText } from "@/batchWords";
import AppIcon from "@/components/AppIcon.vue";
import { useFieldFaults } from "@/fieldFaults";
import { requiredLabel } from "@/formWords";
import { t } from "@/i18n/de";
import { useStrayPress } from "@/strayPress";

const props = defineProps<{
  batch: BatchDetail;
  busy: boolean;
  /** Whether the last release went through is not known: none is offered. */
  unknown: boolean;
  /** The least cap the server takes, where the one sent was less. */
  leastCap: number | null;
}>();
const emit = defineEmits<{ release: [consent: BatchRelease]; reload: []; typed: [] }>();

const spent = computed(() => props.batch.spending.spent_tokens);
const proposal = computed(() => props.batch.proposal);
const mayRelease = computed(() => props.batch.mine && proposal.value !== null && !props.unknown);
/** Nothing is left to pay with: no cap could be typed that is taken. */
const budgetSpent = computed(() => mayRelease.value && props.batch.account_tokens_left === 0 && (proposal.value?.rest_tokens ?? 0) > 0);
const offered = computed(() => mayRelease.value && !budgetSpent.value);
/** A budget granted meanwhile is not asked for by itself. */
const mayReload = computed(() => budgetSpent.value || notEnough.value || (props.batch.held_code === "no_budget" && !props.unknown));
/** The most the account can pay for the batch; null: no limit. */
const most = computed(() => (props.batch.account_tokens_left === null ? null : spent.value + props.batch.account_tokens_left));
const notEnough = computed(() => offered.value && most.value !== null && (proposal.value?.tokens ?? 0) > most.value);
/** Not even for the costs expected. */
const surelyNotEnough = computed(() => notEnough.value && most.value !== null && most.value < spent.value + props.batch.estimate.expected_tokens);

const over = computed(() => isOver(props.batch));
const figures = computed(() => figuresText(props.batch));
const withoutText = computed(() => {
  const count = props.batch.estimate.sources_without;
  return figures.value ? t("batches.release.without", { count }) : t("batches.release.withoutAny", { count });
});
/** Which hints the button is described by. */
const describedBy = computed(() => {
  const { sources_read_since: since, sources_begun_before: twice } = props.batch.estimate;
  return [figures.value && "batch-figures", since && "batch-read-since", twice && "batch-begun"].filter(Boolean).join(" ") || undefined;
});

/** What was typed; null: nothing, the field follows the figures. */
const typed = ref<string | null>(null);
const suggested = computed(() => capText(Math.min(proposal.value?.tokens ?? 0, most.value ?? Infinity)));
const cap = computed({
  get: () => typed.value ?? suggested.value,
  set: (value: string) => {
    typed.value = value;
    clear();
    emit("typed");
  },
});

/** A cap that will not do for all, by what is expected; taken all the same. */
const capShort = computed(() => {
  const count = capOf(cap.value);
  return count !== null && !surelyNotEnough.value && count < spent.value + props.batch.estimate.expected_tokens;
});
const capDescribedBy = computed(() => ["batch-cap-hint", capShort.value && "batch-cap-short", faults.value.cap && "batch-cap-error"].filter(Boolean).join(" "));

// a release went through, or the batch goes another way: what was typed was for the one before
watch([() => props.batch.state, () => props.batch.spending.cap_tokens], () => {
  typed.value = null;
  clear();
});

const button = ref<HTMLElement | null>(null);
const said = ref("");
const { faults, faultsAt, clear } = useFieldFaults<"cap">({
  control: () => "batch-cap",
  submit: button,
  say: (_field, problem) => {
    said.value = t("forms.fieldProblem", { field: t("batches.release.cap"), problem });
  },
});
/** What is wrong is how the cap was typed: so it is, whatever the figures. */
let ofTyping = false;
// any other fault is of the figures it was said for: it goes as they change. One watcher for both, as they come together
watch(
  () => [refusedFor(props.batch), props.leastCap] as const,
  ([figures, least], [figuresBefore, before]) => {
    if (figures !== figuresBefore && !ofTyping) clear();
    if (least === null || least === before) return;
    const count = capText(least);
    // no number would be taken: said as that, not as a least and then a most
    const over = most.value !== null && least > most.value;
    const words = over ? t("batches.release.budgetTooSmall", { count, most: capText(most.value ?? 0) }) : t("batches.release.capTooLow", { count });
    void faultsAt([["cap", words]]);
  },
);

const { replaced, stray } = useStrayPress();
replaced();
watch(
  () => {
    const { sources_begun_before: twice, sources_without: without } = props.batch.estimate;
    return [offered.value, figures.value, suggested.value, proposal.value?.rest_tokens, proposal.value?.price, twice, without].join("|");
  },
  () => replaced(),
);

/** A key held down sends a click with each repeat. */
function keyed(event: KeyboardEvent): void {
  if (event.repeat) event.preventDefault();
}

function reload(): void {
  clear();
  emit("reload");
}

function press(event: MouseEvent): void {
  if (props.busy || !proposal.value || stray(event)) return;
  said.value = "";
  clear();
  const count = capOf(cap.value);
  ofTyping = count === null;
  if (count === null) return void faultsAt([["cap", t("batches.release.capNoNumber")]]);
  if (most.value !== null && count > most.value) {
    return void faultsAt([["cap", t("batches.release.capOverBudget", { count: capText(most.value) })]]);
  }
  emit("release", { cap_tokens: count, shown_rest_tokens: proposal.value.rest_tokens, price: proposal.value.price });
}
</script>

<template>
  <section v-if="!over || spent || batch.spending.cap_tokens !== null" class="release" aria-labelledby="batch-costs">
    <h2 id="batch-costs">{{ t("batches.release.heading") }}</h2>
    <template v-if="!over">
      <p v-if="figures" id="batch-figures">
        {{ figures }} {{ shareText(batch) }} <template v-if="spent">{{ t("batches.release.restOnly") }}</template>
      </p>
      <p v-if="batch.estimate.sources_without" id="batch-without">
        {{ withoutText }}
      </p>
      <p v-if="batch.estimate.sources_read_since" id="batch-read-since">
        {{ t("batches.release.readSince", { count: batch.estimate.sources_read_since }) }}
      </p>
      <p v-if="batch.estimate.sources_begun_before" id="batch-begun" class="release__twice">
        <AppIcon name="warning" /> {{ t("batches.release.begunBefore", { count: batch.estimate.sources_begun_before }) }}
      </p>
    </template>
    <p v-if="batch.spending.cap_tokens !== null" data-test="spent">
      {{ t("batches.release.spent", { spent: tokensText(spent), cap: tokensText(batch.spending.cap_tokens) }) }}
    </p>
    <p v-else-if="spent" data-test="spent">{{ t("batches.release.spentWithoutCap", { spent: tokensText(spent) }) }}</p>
    <p v-if="over && heldTokensText(batch)">{{ heldTokensText(batch) }}</p>
    <p v-if="proposal && priceText(proposal.price)" class="field__hint">{{ priceText(proposal.price) }}</p>
    <p v-if="!batch.mine && !over">{{ t("batches.release.anothers") }}</p>
    <template v-if="offered">
      <p v-if="notEnough">{{ surelyNotEnough ? t("batches.release.surelyNotEnough") : t("batches.release.notEnough") }}</p>
      <div class="field release__cap">
        <label for="batch-cap">{{ requiredLabel(t("batches.release.cap")) }}</label>
        <input
          id="batch-cap"
          v-model="cap"
          type="text"
          inputmode="numeric"
          autocomplete="off"
          aria-required="true"
          :aria-invalid="faults.cap ? 'true' : undefined"
          :aria-describedby="capDescribedBy"
        />
        <p id="batch-cap-hint" class="field__hint">
          {{ t("batches.release.capHint", { count: suggested }) }}
          <template v-if="spent">{{ t("batches.release.spentCounts", { spent: tokensText(spent) }) }}</template>
        </p>
        <p v-if="capShort" id="batch-cap-short" class="field__hint"><AppIcon name="warning" /> {{ t("batches.release.capShort") }}</p>
        <p v-if="faults.cap" id="batch-cap-error" class="field__error"><AppIcon name="warning" /> {{ faults.cap }}</p>
      </div>
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button
        ref="button"
        type="button"
        class="btn primary"
        data-test="release"
        :aria-describedby="describedBy"
        :aria-disabled="busy || undefined"
        @keydown.enter="keyed"
        @click="press"
      >
        {{ t("batches.release.submit") }}
      </button>
    </template>
    <p v-if="budgetSpent">{{ t("batches.release.budgetSpent") }}</p>
    <button v-if="mayReload" type="button" class="btn secondary" data-test="reload" @click="reload">
      {{ t("batches.page.readAgain") }}
    </button>
    <p class="visually-hidden" role="status">{{ said }}</p>
  </section>
</template>

<style scoped>
.release {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  margin-block-end: var(--space-4);
}

.release h2,
.release p {
  margin: 0;
}

.release p {
  max-width: var(--reading-width);
  overflow-wrap: break-word;
}

.release__twice {
  font-weight: 600;
}

.release__cap {
  inline-size: min(24rem, 100%);
  margin-block: var(--space-1);
}
</style>
