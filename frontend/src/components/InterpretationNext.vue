<script setup lang="ts">
/**
 * On to the next row of a document's interpretation that is unreviewed, outdated or left out (plan M3b H3;
 * interpretationWay.ts), after the row `after`, or to the first: it is chosen in the tree, whose page takes the keyboard
 * to what was read of it and says its place (treeJumps.ts). At the end it does not start over by itself, but offers it. That none
 * is left is said once an act on the row (`acted`) saw to the last one, too. Where the row `after` is no more, the page
 * is told (`gone`): it reads its tree again and offers the way from the beginning.
 */
import { onUnmounted, ref, watch } from "vue";
import { isNavigationFailure, NavigationFailureType, useRouter } from "vue-router";

import { ApiError, getNextInterpretation, type NextKind, type NextRow } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import { ROW_PARAM } from "@/documentTree";
import { t } from "@/i18n/de";
import { hereBy, stepTo, wayStep, type WayStep } from "@/interpretationWay";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";

const props = defineProps<{
  documentId: string;
  kind: NextKind;
  /** The statement or node to go on from. */
  after: string | null;
  /** Counts the acts on the row: after each it is asked whether anything is left. */
  acted?: number;
}>();
const emit = defineEmits<{ gone: [words: string] }>();

const router = useRouter();
const button = ref<HTMLButtonElement | null>(null);
const busy = ref(false);
const atEnd = ref(false);
const said = ref("");
const problem = ref<Notice | null>(null);
let gone = false;
onUnmounted(() => (gone = true));

/** The row is chosen in the tree; a draft kept there keeps its row, and nothing is arrived at. */
async function take(step: WayStep): Promise<void> {
  const before = wayStep.value;
  wayStep.value = step;
  const to = { name: "documentTree", params: { id: props.documentId }, query: { [ROW_PARAM]: step.key } };
  const inTree = router.currentRoute.value.name === to.name;
  const failure = await (inTree ? router.replace(to) : router.push(to));
  // the row it stands at is the only one left: arrived at all the same
  const refused = isNavigationFailure(failure) && !isNavigationFailure(failure, NavigationFailureType.duplicated);
  if (refused && wayStep.value === step) wayStep.value = before;
}

/** Nothing of the kind is left anywhere: the way is through, and what is offered next is what is to review. */
function sayDone(): void {
  atEnd.value = false;
  said.value = sayAnew(said.value, t(`interpretation.way.done.${props.kind}`));
  wayStep.value = null;
  hereBy.value = null;
}

function stay(found: NextRow): void {
  if (!found.total) return sayDone();
  atEnd.value = true;
  said.value = sayAnew(said.value, t("interpretation.way.end", { count: found.total }));
}

async function go(): Promise<void> {
  if (busy.value) return; // the button stays focusable while busy, so it can be pressed again
  busy.value = true;
  problem.value = null;
  try {
    const found = await getNextInterpretation(props.documentId, props.kind, atEnd.value ? null : props.after);
    if (gone) return;
    const step = stepTo(props.documentId, props.kind, found);
    if (step) {
      atEnd.value = false;
      said.value = "";
      await take(step);
    } else stay(found);
  } catch (error) {
    if (error instanceof ApiError && error.code === "no_statement") {
      emit("gone", t("interpretation.way.gone", { next: t(`interpretation.way.next.${props.kind}`) }));
    } else problem.value = failureNotice(error, t("interpretation.way.failed"));
  } finally {
    busy.value = false;
  }
}

defineExpose({ focus: () => button.value?.focus() });

watch(
  () => props.acted,
  async () => {
    said.value = "";
    try {
      const found = await getNextInterpretation(props.documentId, props.kind, props.after);
      if (!gone && !found.total) sayDone();
    } catch {
      // the act itself went well and said so; the way on asks again once it is taken
    }
  },
);
</script>

<template>
  <div class="interpretation-next">
    <p v-if="problem" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
    <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
    <button ref="button" type="button" class="btn secondary btn-sm" :aria-disabled="busy || undefined" @click="go">
      {{ atEnd ? t("interpretation.way.again") : t(`interpretation.way.next.${kind}`) }}
    </button>
    <!-- always in the page, so its first words are read out -->
    <p class="interpretation-next__said" role="status" data-test="interpretation-way">{{ said }}</p>
  </div>
</template>

<style scoped>
.interpretation-next {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
  margin-block: var(--space-1);
}

.interpretation-next p {
  margin: 0;
}
</style>
