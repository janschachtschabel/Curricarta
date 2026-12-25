<script setup lang="ts">
/**
 * From the sources picked in the register to a batch (plan M4v B5): how many are picked, and the form that makes one
 * of them - its title, and the sector and Länder for those that name none of their own. Nothing costs here: the batch
 * prepares, and its page says what reading would cost. Sources the server refuses are named, with the way to take
 * them out of the choice. An answer that did not come is looked for in the list of batches first (batchMaking.ts).
 */
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { ApiError, MAX_BATCH_TITLE_SIGNS, MOST_BATCH_SOURCES, type Batch, type Sector } from "@/api";
import { useBatchChoice } from "@/batchChoice";
import { MadeLate, MakingUnknown, useBatchMaking } from "@/batchMaking";
import AppIcon from "@/components/AppIcon.vue";
import NoticeText from "@/components/NoticeText.vue";
import RegionBoxes from "@/components/RegionBoxes.vue";
import { useFieldFaults, type Fault } from "@/fieldFaults";
import { requiredLabel } from "@/formWords";
import { messages, t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";
import { entryName } from "@/registerWords";
import { useStrayPress } from "@/strayPress";

const SECTORS = Object.keys(messages.documents.sectors) as Sector[];
const router = useRouter();
const { chosen, drop, clear: giveUp } = useBatchChoice();
const make = useBatchMaking();

const open = ref(false);
const title = ref("");
const sector = ref<Sector | "">("");
const regions = ref<string[]>([]);
const busy = ref(false);
const failure = ref<Notice | null>(null);
/** Whether it was made is not known: the list of batches says it. */
const unknown = ref(false);
/** One made after all, of another title or other sources than the form now has. */
const late = shallowRef<Batch | null>(null);
/** The sources a refusal named. */
const refused = shallowRef<string[]>([]);
/** The sources without a sector by the server's word, though they had one as they were picked. */
const lacking = shallowRef<string[]>([]);

const count = ref<HTMLElement | null>(null);
const opener = ref<HTMLElement | null>(null);
const button = ref<HTMLElement | null>(null);
const said = ref("");
const { faults, faultsAt, clear } = useFieldFaults<"title" | "sector">({
  control: (field) => `batch-${field}`,
  submit: button,
  say: (field, problem) => {
    said.value = t("forms.fieldProblem", { field: t(field === "title" ? "batches.start.title" : "documents.start.sector"), problem });
  },
});

const picked = computed(() => [...chosen.value.values()]);
const tooMany = computed(() => picked.value.length > MOST_BATCH_SOURCES);
const withoutSector = computed(() => picked.value.filter((entry) => !entry.sector || lacking.value.includes(entry.id)).length);
const withoutLand = computed(() => picked.value.filter((entry) => !entry.country).length);
const refusedNames = computed(() => refused.value.flatMap((id) => chosen.value.get(id) ?? []));

const { replaced, stray } = useStrayPress();
let left = false;
onBeforeUnmount(() => {
  left = true;
});

watch(picked, (now) => {
  if (!now.length) open.value = false;
});

async function openForm(): Promise<void> {
  if (tooMany.value) return;
  open.value = true;
  replaced();
  await nextTick();
  document.getElementById("batch-title")?.focus();
}

async function close(): Promise<void> {
  open.value = false;
  await nextTick();
  opener.value?.focus();
}

async function empty(): Promise<void> {
  giveUp();
  await nextTick();
  count.value?.focus();
}

/** The refused ones out of the choice: the form goes on with the others. */
async function leaveOut(): Promise<void> {
  drop(refused.value);
  refused.value = [];
  failure.value = null;
  await nextTick();
  (button.value ?? count.value)?.focus();
}

function faultsIn(): Fault<"title" | "sector">[] {
  const found: Fault<"title" | "sector">[] = [];
  if (!title.value.trim()) found.push(["title", t("batches.start.titleMissing")]);
  if (withoutSector.value && !sector.value) found.push(["sector", t("documents.start.sectorMissing")]);
  return found;
}

async function failed(error: unknown): Promise<void> {
  const named = error instanceof ApiError ? error.details.source_ids : undefined;
  const ids = Array.isArray(named) ? named.filter((id): id is string => typeof id === "string") : [];
  if (error instanceof ApiError && error.code === "sector_missing" && !sector.value) {
    lacking.value = ids;
    await nextTick();
    return faultsAt([["sector", t("documents.start.sectorMissing")]]);
  }
  refused.value = ids;
  if (error instanceof MadeLate) {
    late.value = error.batch;
    replaced(); // a second press was meant for the first try
    failure.value = { text: t("batches.start.late"), failed: true };
    return;
  }
  unknown.value = error instanceof MakingUnknown;
  failure.value = unknown.value ? { text: t("batches.start.unknown"), failed: true } : failureNotice(error, t("batches.start.failed"));
}

async function submit(): Promise<void> {
  if (busy.value || stray()) return; // the button stays focusable while busy, so it can be pressed again
  failure.value = null;
  refused.value = [];
  late.value = null;
  unknown.value = false;
  said.value = "";
  clear();
  const found = faultsIn();
  if (found.length || tooMany.value) return faultsAt(found);
  busy.value = true;
  const ids = picked.value.map((entry) => entry.id);
  try {
    const id = await make({
      title: title.value.trim(),
      source_ids: ids,
      sector: withoutSector.value ? sector.value || undefined : undefined,
      regions: withoutLand.value ? regions.value : [],
    });
    drop(ids);
    // who left meanwhile is not pulled back
    if (!left) await router.push({ name: "batch", params: { id } });
  } catch (error) {
    await failed(error);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="batch-start" data-test="batch-start">
    <!-- tabindex -1: where the keyboard goes once the choice is given up -->
    <p ref="count" role="status" tabindex="-1" data-test="chosen">
      {{ picked.length ? t("batches.start.chosen", { count: picked.length }) : t("batches.start.none") }}
    </p>
    <p v-if="tooMany" id="batch-too-many" class="field__error">
      <AppIcon name="warning" /> {{ t("batches.start.tooMany", { most: MOST_BATCH_SOURCES }) }}
    </p>
    <div v-if="picked.length" class="batch-start__ways">
      <button
        v-if="!open"
        ref="opener"
        type="button"
        class="btn primary"
        data-test="batch-open"
        :aria-disabled="tooMany || undefined"
        :aria-describedby="tooMany ? 'batch-too-many' : undefined"
        @click="openForm"
      >
        {{ t("batches.start.open", { count: picked.length }) }}
      </button>
      <button type="button" class="btn secondary" data-test="choice-clear" @click="empty">{{ t("batches.start.clear") }}</button>
    </div>
    <form v-if="open" class="card batch-start__form" novalidate aria-labelledby="batch-start" data-test="batch-form" @submit.prevent="submit">
      <h3 id="batch-start">{{ t("batches.start.heading", { count: picked.length }) }}</h3>
      <p>{{ t("batches.start.intro") }}</p>
      <div class="field">
        <label for="batch-title">{{ requiredLabel(t("batches.start.title")) }}</label>
        <input
          id="batch-title"
          v-model="title"
          type="text"
          autocomplete="off"
          aria-required="true"
          :maxlength="MAX_BATCH_TITLE_SIGNS"
          :aria-invalid="faults.title ? 'true' : undefined"
          :aria-describedby="faults.title ? 'batch-title-error' : undefined"
        />
        <p v-if="faults.title" id="batch-title-error" class="field__error"><AppIcon name="warning" /> {{ faults.title }}</p>
      </div>
      <div v-if="withoutSector" class="field">
        <label for="batch-sector">{{ requiredLabel(t("documents.start.sector")) }}</label>
        <select
          id="batch-sector"
          v-model="sector"
          aria-required="true"
          :aria-invalid="faults.sector ? 'true' : undefined"
          :aria-describedby="faults.sector ? 'batch-sector-hint batch-sector-error' : 'batch-sector-hint'"
        >
          <option value="">{{ t("documents.start.sectorChoose") }}</option>
          <option v-for="code in SECTORS" :key="code" :value="code">{{ messages.documents.sectors[code] }}</option>
        </select>
        <p id="batch-sector-hint" class="field__hint">{{ t("batches.start.sectorHint", { count: withoutSector }) }}</p>
        <p v-if="faults.sector" id="batch-sector-error" class="field__error"><AppIcon name="warning" /> {{ faults.sector }}</p>
      </div>
      <RegionBoxes v-if="withoutLand" v-model="regions" data-test="batch-regions" :hint="t('batches.start.regionsHint', { count: withoutLand })" />
      <div v-if="failure" class="batch-start__failure">
        <p class="field__error" role="alert" data-test="batch-failure"><AppIcon name="warning" /> <NoticeText :notice="failure" /></p>
        <RouterLink v-if="unknown" :to="{ name: 'batches' }" data-test="batch-failure-list">{{ t("batches.page.back") }}</RouterLink>
        <RouterLink v-if="late" :to="{ name: 'batch', params: { id: late.id } }" data-test="batch-late"><bdi>{{ late.title }}</bdi></RouterLink>
        <template v-if="refusedNames.length">
          <ul data-test="batch-refused">
            <li v-for="entry in refusedNames" :key="entry.id"><bdi>{{ entryName(entry) }}</bdi></li>
          </ul>
          <button type="button" class="btn secondary" data-test="batch-drop" @click="leaveOut">
            {{ t("batches.start.drop", { count: refusedNames.length }) }}
          </button>
        </template>
      </div>
      <div class="batch-start__ways">
        <!-- aria-disabled, not disabled: a disabled button drops the focus it holds -->
        <button ref="button" type="submit" class="btn primary" data-test="batch-make" :aria-disabled="busy || undefined">
          {{ t("batches.start.submit") }}
        </button>
        <button type="button" class="btn secondary" data-test="batch-close" @click="close">{{ t("batches.start.close") }}</button>
      </div>
      <p class="visually-hidden" role="status">{{ said }}</p>
    </form>
  </div>
</template>

<style scoped>
.batch-start {
  display: grid;
  gap: var(--space-1);
  margin-block-end: var(--space-2);
}

.batch-start p,
.batch-start h3 {
  margin: 0;
}

.batch-start__ways {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.batch-start__form {
  display: grid;
  gap: var(--space-2);
  margin: 0;
}

.batch-start__form p {
  max-width: var(--reading-width);
}

.batch-start__failure {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
}

.batch-start__failure a {
  overflow-wrap: anywhere;
}

.batch-start__failure ul {
  margin: 0;
  padding-inline-start: var(--space-3);
  overflow-wrap: anywhere;
}
</style>
