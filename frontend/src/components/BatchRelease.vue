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
import { capOf, capText, openCount, priceText, rangeText, tokensText } from "@/batchWords";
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
const emit = defineEmits<{ release: [consent: BatchRelease]; reload: [] }>();

const spent = computed(() => props.batch.spending.spent_tokens);
const proposal = computed(() => props.batch.proposal);
const mayRelease = computed(() => props.batch.mine && proposal.value !== null && !props.unknown);
/** Nothing is left to pay with: no cap could be typed that is taken. */
const budgetSpent = computed(() => mayRelease.value && props.batch.account_tokens_left === 0 && (proposal.value?.rest_tokens ?? 0) > 0);
const offered = computed(() => mayRelease.value && !budgetSpent.value);
/** A budget granted meanwhile is not asked for by itself. */
const mayReload = computed(() => budgetSpent.value || (props.batch.held_code === "no_budget" && !props.unknown));
/** The most the account can pay for the batch; null: no limit. */
const most = computed(() => (props.batch.account_tokens_left === null ? null : spent.value + props.batch.account_tokens_left));
const notEnough = computed(() => offered.value && most.value !== null && (proposal.value?.tokens ?? 0) > most.value);

const figures = computed(() => {
  const { estimate, account_tokens_left: left, mine } = props.batch;
  const count = openCount(props.batch) - estimate.sources_without;
  if (count <= 0) return "";
  const cost = { tokens: rangeText(estimate.expected_tokens, estimate.unfavourable_tokens), count };
  if (!mine) return t("batches.release.figuresOfAnother", cost);
  return left === null ? t("batches.release.figuresNoLimit", cost) : t("batches.release.figures", { ...cost, left: tokensText(left, "left") });
});

/** What was typed; null: nothing, the field follows the figures. */
const typed = ref<string | null>(null);
const suggested = computed(() => capText(Math.min(proposal.value?.tokens ?? 0, most.value ?? Infinity)));
const cap = computed({
  get: () => typed.value ?? suggested.value,
  set: (value: string) => {
    typed.value = value;
    clear();
  },
});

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
watch(
  () => props.leastCap,
  (least) => {
    if (least !== null) void faultsAt([["cap", t("batches.release.capTooLow", { count: capText(least) })]]);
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

function press(event: MouseEvent): void {
  if (props.busy || !proposal.value || stray(event)) return;
  said.value = "";
  clear();
  const count = capOf(cap.value);
  if (count === null) return void faultsAt([["cap", t("batches.release.capNoNumber")]]);
  if (most.value !== null && count > most.value) {
    return void faultsAt([["cap", t("batches.release.capOverBudget", { count: capText(most.value) })]]);
  }
  emit("release", { cap_tokens: count, shown_rest_tokens: proposal.value.rest_tokens, price: proposal.value.price });
}
</script>

<template>
  <section class="release" aria-labelledby="batch-costs">
    <h2 id="batch-costs">{{ t("batches.release.heading") }}</h2>
    <p v-if="figures" id="batch-figures">{{ figures }}</p>
    <p v-if="batch.estimate.sources_without" id="batch-without">
      {{ t("batches.release.without", { count: batch.estimate.sources_without }) }}
    </p>
    <p v-if="batch.estimate.sources_begun_before" id="batch-begun" class="release__twice">
      <AppIcon name="warning" /> {{ t("batches.release.begunBefore", { count: batch.estimate.sources_begun_before }) }}
    </p>
    <p v-if="batch.spending.cap_tokens !== null" data-test="spent">
      {{ t("batches.release.spent", { spent: tokensText(spent), cap: tokensText(batch.spending.cap_tokens) }) }}
    </p>
    <p v-else-if="spent" data-test="spent">{{ t("batches.release.spentWithoutCap", { spent: tokensText(spent) }) }}</p>
    <p v-if="proposal && priceText(proposal.price)" class="field__hint">{{ priceText(proposal.price) }}</p>
    <p v-if="!batch.mine && proposal">{{ t("batches.release.anothers") }}</p>
    <template v-if="offered">
      <p v-if="notEnough">{{ t("batches.release.notEnough") }}</p>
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
          :aria-describedby="faults.cap ? 'batch-cap-hint batch-cap-error' : 'batch-cap-hint'"
        />
        <p id="batch-cap-hint" class="field__hint">
          {{ t("batches.release.capHint") }}
          <template v-if="spent">{{ t("batches.release.spentCounts", { spent: tokensText(spent) }) }}</template>
        </p>
        <p v-if="faults.cap" id="batch-cap-error" class="field__error"><AppIcon name="warning" /> {{ faults.cap }}</p>
      </div>
      <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
      <button
        ref="button"
        type="button"
        class="btn primary"
        data-test="release"
        :aria-describedby="batch.estimate.sources_begun_before ? 'batch-figures batch-begun' : 'batch-figures'"
        :aria-disabled="busy || undefined"
        @keydown.enter="keyed"
        @click="press"
      >
        {{ t("batches.release.submit") }}
      </button>
    </template>
    <p v-if="budgetSpent">{{ t("batches.release.budgetSpent") }}</p>
    <button v-if="mayReload" type="button" class="btn secondary" data-test="reload" @click="emit('reload')">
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
