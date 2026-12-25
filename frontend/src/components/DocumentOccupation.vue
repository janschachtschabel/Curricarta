<script setup lang="ts">
/**
 * The occupation a document of vocational education trains for, on its page (plan M3c F2; backend
 * app/api/occupations.py): of each of its specifications (SpecificationOccupations), read by who reads the document and
 * decided on by the editors, whether it is frozen or not. What a text names without saying which occupation is compared
 * anew by the server each time, at some cost: asked for the editors alone, where a specification has none confirmed, and
 * again only once something of it changed. Read as sectionReading.ts reads. Where names and codes come from is said.
 */
import { computed, nextTick, onMounted, ref, watch } from "vue";

import { getOccupations, getOpenOccupations, type DocumentOccupations, type OpenSpecification, type TrainedSpecification } from "@/api";
import EmptyState from "@/components/EmptyState.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import PartialState from "@/components/PartialState.vue";
import SpecificationOccupations from "@/components/SpecificationOccupations.vue";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";
import { useOccupationDecisions } from "@/occupationDecisions";
import { statusOf } from "@/reviewStatus";
import { useSectionReading } from "@/sectionReading";
import { isEditor } from "@/session";

const props = defineProps<{ documentId: string; refresh: number; frozen?: boolean }>();

const heading = ref<HTMLElement | null>(null);
const { shown, failure, hidden, pending, load, retry } = useSectionReading<DocumentOccupations>(
  () => getOccupations(props.documentId),
  t("occupations.loadFailed"),
  heading,
);
const { busy, problem, said, acts } = useOccupationDecisions(() => props.documentId, readAfter);

/** Read after a decision: done once that is shown, also where the page's own reading overtook this one. */
async function readAfter(): Promise<void> {
  await load();
  if (!pending.value) return;
  await new Promise<void>((resolve) => {
    watch(pending, () => resolve(), { once: true, flush: "sync" });
  });
}

const specifications = computed(() => shown.value?.specifications ?? []);
const editable = computed(() => isEditor() && !hidden.value);
const choosable = computed(() => editable.value && shown.value !== null && shown.value.directory !== null);
const linked = computed(() => specifications.value.flatMap(({ links }) => links));
const inEsco = computed(() => linked.value.some(({ alignments }) => alignments.length > 0));

const open = ref<OpenSpecification[]>([]);
const openFailure = ref<Notice | null>(null);
/** They are being compared, which may take a while. */
const comparing = ref(false);
let asked = 0;

const isSettled = ({ links }: TrainedSpecification) => links.some((link) => statusOf(link.review_status) === "confirmed");
/** What the names in question depend on; empty where there are none to ask for. */
const unsettled = computed(() => {
  if (!choosable.value) return "";
  const rows = specifications.value.filter((one) => !isSettled(one));
  return rows.length ? JSON.stringify(rows.map((one) => [one.id, one.field_text, one.title, one.links.map(({ id, revision }) => [id, revision])])) : "";
});
const inQuestion = (one: TrainedSpecification) =>
  isSettled(one) ? [] : (open.value.find(({ specification_id }) => specification_id === one.id)?.names ?? []);

async function askOpen(): Promise<void> {
  const mine = ++asked;
  comparing.value = true;
  try {
    const found = unsettled.value ? await getOpenOccupations(props.documentId) : [];
    if (mine !== asked) return;
    open.value = found;
    openFailure.value = null;
  } catch (error) {
    if (mine !== asked) return;
    open.value = [];
    openFailure.value = failureNotice(error, t("occupations.openFailed"));
  }
  comparing.value = false;
}

const partial = computed(() => (shown.value === null ? null : (failure.value ?? openFailure.value)));

/** What failed is asked again; the keyboard, once its button went, to the heading. */
async function retryPart(): Promise<void> {
  if (failure.value) return retry();
  await askOpen();
  await nextTick();
  if (focusIsFree()) heading.value?.focus();
}

watch(unsettled, askOpen);
watch(() => props.refresh, () => void load());
onMounted(load);
</script>

<template>
  <section class="occupation" aria-labelledby="document-occupation">
    <!-- tabindex -1: where the keyboard goes once a retry's button went -->
    <h2 id="document-occupation" ref="heading" tabindex="-1">{{ t("occupations.heading") }}</h2>
    <p class="occupation__note">{{ t("occupations.intro") }}</p>
    <template v-if="shown === null">
      <EmptyState v-if="hidden" :level="3" :title="t('conversionPage.hiddenTitle')" :body="t('refusals.file_hidden')" />
      <ErrorState v-else-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="retry()" />
      <LoadingState v-else :label="t('occupations.loading')" />
    </template>
    <EmptyState v-else-if="!specifications.length && frozen" :level="3" :title="t('occupations.frozenNoneTitle')" :body="t('occupations.frozenNoneBody')" />
    <EmptyState v-else-if="!specifications.length" :level="3" :title="t('occupations.noneTitle')" :body="t('occupations.noneBody')" />
    <template v-else>
      <p v-if="editable && !choosable" class="occupation__note">{{ t("occupations.notLoaded") }}</p>
      <SpecificationOccupations
        v-for="one in specifications"
        :key="one.id"
        :specification="one"
        :named="specifications.length > 1"
        :open="inQuestion(one)"
        :editable="editable"
        :withheld="shown.wording !== 'full'"
        :choosable="choosable"
        :busy="busy"
        :problem="problem"
        :acts="acts"
      />
    </template>
    <LoadingState v-if="comparing" :label="t('occupations.comparing')" />
    <!-- always in the page, so the first word is read out -->
    <p class="occupation__status" role="status" data-test="occupation-status">{{ said }}</p>
    <PartialState :notice="partial" :retry="!hidden" @retry="retryPart()" />
    <p v-if="linked.length || choosable" class="occupation__source">{{ t("occupations.source") }}</p>
    <p v-if="inEsco" class="occupation__source">
      {{ t("alignments.sources.esco") }} <span lang="en">{{ t("alignments.sources.escoNotice") }}</span>
    </p>
  </section>
</template>

<style scoped>
.occupation {
  display: grid;
  gap: var(--space-3);
  align-content: start;
  min-inline-size: 0;
}

.occupation h2,
.occupation p {
  min-inline-size: 0;
  margin: 0;
  overflow-wrap: anywhere;
}

/* Empty, it takes no room - as a cell of the grid its gap would stand twice - but stays in the page. */
.occupation__status:empty {
  position: absolute;
}

.occupation__note,
.occupation__source {
  max-width: var(--reading-width);
  color: var(--text-muted);
}

.occupation__source {
  font-size: var(--step--1);
}
</style>
