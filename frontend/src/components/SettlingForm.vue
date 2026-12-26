<script setup lang="ts">
/**
 * What a row lacks, written by an editor (plan M4 A2; settlingDraft.ts): its work - the one proposed, one like it,
 * another there is, or a new one -, its issuer and its edition, as far as each is lacking. Nothing is sent from here:
 * every word is handed on (`draft`) and stands in the row, which is sent with its pass. What the server would not take
 * is said at its field once that was left.
 */
import { computed, nextTick, onMounted, ref, useId, watch } from "vue";

import type { SettlingRow, SettlingWork } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import SearchPicker from "@/components/SearchPicker.vue";
import { shortTitleOk, workWords } from "@/documentMeta";
import { slugs } from "@/documentRevision";
import { requiredLabel } from "@/formWords";
import { messages, t } from "@/i18n/de";
import { COUNTRIES, MAX_SEARCH_SIGNS } from "@/registerFilters";
import { hasBeginning, isUnfinished, lacks, lacksWork, newWorkOf, type SettlingDraft, type SettlingWritten, type WorkChoice } from "@/settlingDraft";
import { useWorkSearch } from "@/workSearch";

const props = defineProps<{ row: SettlingRow; draft: SettlingDraft; offered?: SettlingWork | null }>();
const emit = defineEmits<{ draft: [changes: SettlingWritten]; reset: []; close: [] }>();

const id = useId();
const root = ref<HTMLElement | null>(null);

/** The works there are that may be the row's: first the one its new one would double, then the one proposed. */
const known = computed(() => {
  const { proposal } = props.row;
  const found = [props.offered, proposal?.work, ...(proposal?.similar_works ?? [])].filter((work): work is SettlingWork => Boolean(work?.id));
  return found.filter((work, at) => found.findIndex((one) => one.id === work.id) === at);
});

/** Another there is, to be looked for. */
const looking = ref(false);
/** By the draft, which may follow another proposal while the form is open: what is ticked is what is sent. */
const mode = computed(() => {
  const { work } = props.draft;
  if (work.kind === "new") return "new";
  if (looking.value) return "search";
  if (work.kind === "none") return "";
  return known.value.some((one) => one.id === work.work.id) ? `known:${work.work.id}` : "search";
});
const search = useWorkSearch();
const { words, chosen, hits, searching, failure, found } = search;

const setWork = (work: WorkChoice): void => emit("draft", { work });

/** A new one begins from the one proposed, else from what the curriculum itself says. */
function freshWork(): WorkChoice {
  const { proposal, title, regions } = props.row;
  if (proposal?.work && proposal.work.id === null) return newWorkOf(proposal.work);
  const begun = proposal?.unfinished_work ?? { title: title ?? "", short_title: "" };
  return { kind: "new", title: begun.title, region: regions.length === 1 ? regions[0] : "", short_title: begun.short_title };
}

function pick(value: string): void {
  looking.value = value === "search";
  const work = known.value.find((one) => `known:${one.id}` === value);
  if (work) setWork({ kind: "known", work });
  else if (value === "new") setWork(freshWork());
  else setWork(chosen.value ? { kind: "known", work: chosen.value } : { kind: "none" });
}
watch(chosen, (work) => {
  if (looking.value) setWork(work ? { kind: "known", work } : { kind: "none" });
});

const fresh = computed(() => (props.draft.work.kind === "new" ? props.draft.work : null));
const valueOf = (event: Event): string => (event.target as HTMLInputElement | HTMLSelectElement).value;
function setNew(field: "title" | "region" | "short_title", event: Event): void {
  if (fresh.value) setWork({ ...fresh.value, [field]: valueOf(event) });
}

function setComplete(event: Event): void {
  if (fresh.value) setWork({ ...fresh.value, complete: (event.target as HTMLInputElement).checked });
}

type Field = "title" | "region" | "short_title" | "issuer" | "edition";
const left = ref(new Set<Field>());
const leave = (field: Field): void => void (left.value = new Set([...left.value, field]));
const PROBLEMS: Record<Field, () => string> = {
  title: () => (fresh.value?.title.trim() ? "" : t("documents.tree.problems.required")),
  region: () => (fresh.value?.region ? "" : t("documents.page.edition.workRegionChoose")),
  short_title: () => (shortTitleOk(fresh.value?.short_title ?? "") ? "" : t("documents.page.edition.workShortTitleBad")),
  issuer: () => (slugs(props.draft.issuer) ? "" : t("settling.form.signs")),
  edition: () => (slugs(props.draft.edition) ? "" : t("settling.form.signs")),
};
const problems = computed(() => {
  const at = (field: Field): string => {
    // said at once: the field is filled, and looks as if it were done
    const begun = (field === "title" || field === "short_title") && fresh.value !== null && !fresh.value.complete && isUnfinished(props.row, field, fresh.value[field]);
    if (begun) return t("settling.form.unfinished");
    return left.value.has(field) ? PROBLEMS[field]() : "";
  };
  return { title: at("title"), region: at("region"), short_title: at("short_title"), issuer: at("issuer"), edition: at("edition") };
});
const describedBy = (field: Field, hint: boolean): string | undefined =>
  [hint ? `${id}-${field}-hint` : "", problems.value[field] ? `${id}-${field}-error` : ""].filter(Boolean).join(" ") || undefined;

const NAMED = [
  { part: "issuer", label: t("settling.row.issuer"), hint: t("settling.form.issuerHint") },
  { part: "edition", label: t("settling.row.edition"), hint: t("settling.form.editionHint") },
] as const;

/** Whether there is a proposal to go back to. */
const proposed = computed(() => {
  const { proposal } = props.row;
  return Boolean(proposal && (proposal.work || proposal.issuer || proposal.edition));
});
async function reset(): Promise<void> {
  emit("reset");
  await nextTick();
  left.value = new Set();
  looking.value = false;
}

onMounted(() => root.value?.querySelector<HTMLElement>("input:checked, input, select")?.focus());
</script>

<template>
  <div ref="root" class="settling-form" data-test="row-form">
    <fieldset v-if="lacksWork(row)" class="settling-form__works" :aria-describedby="`${id}-work-hint`">
      <legend>{{ t("settling.form.work") }}</legend>
      <p :id="`${id}-work-hint`" class="field__hint">{{ t("settling.form.workHint") }}</p>
      <label v-for="work in known" :key="work.id!">
        <input type="radio" :name="`${id}-work`" :checked="mode === `known:${work.id}`" @change="pick(`known:${work.id}`)" />
        <bdi>{{ workWords({ ...work, id: work.id!, iri: null }) }}</bdi>
      </label>
      <label><input type="radio" :name="`${id}-work`" :checked="mode === 'search'" @change="pick('search')" /> {{ t("settling.form.another") }}</label>
      <label><input type="radio" :name="`${id}-work`" :checked="mode === 'new'" @change="pick('new')" /> {{ t("settling.form.fresh") }}</label>
    </fieldset>
    <SearchPicker
      v-if="lacksWork(row) && mode === 'search'"
      v-model="words"
      :field="{ id: `${id}-work_id`, invalid: false }"
      :label="requiredLabel(t('documents.page.edition.workChosen'))"
      :list-label="t('documents.page.edition.workList')"
      :hits="hits"
      :status="found"
      :searching="searching"
      :failure="failure"
      :most="MAX_SEARCH_SIGNS"
      @choose="search.choose"
      @again="search.ask()"
    >
      <template #default="{ hit }"><bdi>{{ workWords(hit) }}</bdi></template>
    </SearchPicker>
    <template v-if="lacksWork(row) && fresh">
      <div class="field">
        <label :for="`${id}-title`">{{ requiredLabel(t("documents.page.edition.workTitle")) }}</label>
        <input :id="`${id}-title`" type="text" maxlength="1000" autocomplete="off" aria-required="true" :value="fresh.title" :aria-invalid="Boolean(problems.title) || undefined" :aria-describedby="describedBy('title', false)" @input="setNew('title', $event)" @blur="leave('title')" />
        <p v-if="problems.title" :id="`${id}-title-error`" class="field__error"><AppIcon name="warning" /> {{ problems.title }}</p>
      </div>
      <div class="field">
        <label :for="`${id}-region`">{{ requiredLabel(t("documents.page.edition.workRegion")) }}</label>
        <select :id="`${id}-region`" class="form-select" aria-required="true" :value="fresh.region" :aria-invalid="Boolean(problems.region) || undefined" :aria-describedby="describedBy('region', false)" @change="setNew('region', $event)" @blur="leave('region')">
          <option value="">{{ t("documents.page.edition.workRegionPlaceholder") }}</option>
          <option v-for="code in COUNTRIES" :key="code" :value="code">{{ messages.sources.countries[code] }}</option>
        </select>
        <p v-if="problems.region" :id="`${id}-region-error`" class="field__error"><AppIcon name="warning" /> {{ problems.region }}</p>
      </div>
      <div class="field">
        <label :for="`${id}-short_title`">{{ requiredLabel(t("documents.page.edition.workShortTitle")) }}</label>
        <input :id="`${id}-short_title`" type="text" maxlength="200" autocomplete="off" spellcheck="false" aria-required="true" :value="fresh.short_title" :aria-invalid="Boolean(problems.short_title) || undefined" :aria-describedby="describedBy('short_title', true)" @input="setNew('short_title', $event)" @blur="leave('short_title')" />
        <p v-if="problems.short_title" :id="`${id}-short_title-error`" class="field__error"><AppIcon name="warning" /> {{ problems.short_title }}</p>
        <p :id="`${id}-short_title-hint`" class="field__hint">{{ t("documents.page.edition.workShortTitleHint") }}</p>
      </div>
      <label v-if="hasBeginning(row, fresh)" class="settling-form__complete">
        <input type="checkbox" :checked="fresh.complete" @change="setComplete" /> {{ t("settling.form.complete") }}
      </label>
    </template>
    <template v-for="{ part, label, hint } in NAMED" :key="part">
      <div v-if="lacks(row, part)" class="field">
        <label :for="`${id}-${part}`">{{ requiredLabel(label) }}</label>
        <input :id="`${id}-${part}`" type="text" maxlength="1000" autocomplete="off" aria-required="true" :value="draft[part]" :aria-invalid="Boolean(problems[part]) || undefined" :aria-describedby="describedBy(part, true)" @input="emit('draft', { [part]: valueOf($event) })" @blur="leave(part)" />
        <p v-if="problems[part]" :id="`${id}-${part}-error`" class="field__error"><AppIcon name="warning" /> {{ problems[part] }}</p>
        <p :id="`${id}-${part}-hint`" class="field__hint">{{ hint }}</p>
      </div>
    </template>
    <p class="field__hint">{{ t("settling.form.kept") }}</p>
    <div class="settling-form__ways">
      <button type="button" class="btn secondary" @click="emit('close')">{{ t("settling.form.close") }}</button>
      <button type="button" class="btn link" @click="reset">
        <template v-if="proposed">{{ t("settling.form.reset") }}</template>
        <template v-else>{{ t("settling.form.discard") }}</template>
      </button>
    </div>
  </div>
</template>

<style scoped>
.settling-form {
  display: grid;
  gap: var(--space-2);
  max-width: var(--reading-width);
}

.settling-form p,
.settling-form .field {
  margin: 0;
}

.settling-form__works {
  display: grid;
  gap: var(--space-1);
  margin: 0;
  padding: 0;
  border: 0;
  min-inline-size: 0;
}

.settling-form__works legend {
  padding: 0;
  font-weight: 600;
}

.settling-form__complete,
.settling-form__works label {
  display: flex;
  align-items: start;
  gap: var(--space-1);
  min-height: 24px;
  overflow-wrap: anywhere;
}

/* The radio beside its name, as .work-form__choice has it (WorkForm.vue). WCAG 2.5.8: 24px at least. */
.settling-form__complete input[type="checkbox"],
.settling-form__works input[type="radio"] {
  flex: none;
  inline-size: 1.5rem;
  block-size: 1.5rem;
  min-height: 0;
  margin: 0;
  padding: 0;
}

.settling-form__ways {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-2);
}
</style>
