<script setup lang="ts">
/**
 * A concept to choose by its name (plan M3b H1): a combobox with a list below it, after the ARIA pattern - the
 * keyboard stays in the field, the arrows walk the list, Enter takes the one marked and submits nothing, Escape closes
 * the list, and once more lets the choice go. How many were found is said (conceptSearch.ts). With a document, its own
 * proposals are found too, each named one. What to do with the concept is the caller's: while it is sent (`busy`)
 * nothing more is taken, and where it was refused (`problem`) what was typed stays.
 */
import { computed, nextTick, onMounted, ref, useId, watch } from "vue";

import { MOST_SEARCHED, type ConceptClass, type ConceptHit } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import { MOST_FOUND, useConceptSearch } from "@/conceptSearch";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";
import type { Notice } from "@/notice";

const props = defineProps<{
  conceptClass: Exclude<ConceptClass, "area">;
  /** The document whose own proposals are found beside everybody's concepts. */
  documentId?: string;
  busy: boolean;
  problem: Notice | null;
}>();
const emit = defineEmits<{ choose: [hit: ConceptHit]; cancel: [] }>();

const id = useId();
const input = ref<HTMLInputElement | null>(null);
const words = ref("");
const { hits, searching, failure, ask } = useConceptSearch(words, () => ({
  documentId: props.documentId,
  conceptClass: props.conceptClass,
}));
// closed by Escape until an arrow or other words open it again
const closed = ref(false);
/** The place of the hit the arrows marked; -1: none. */
const marked = ref(-1);

const found = computed(() => hits.value ?? []);
const open = computed(() => !closed.value && found.value.length > 0);
const status = computed(() => {
  if (props.busy) return t("interpretation.picker.saving");
  const count = hits.value?.length;
  if (count === undefined) return "";
  if (!count) return t("interpretation.picker.foundNone");
  return t(count < MOST_FOUND ? "interpretation.picker.found" : "interpretation.picker.foundMost", { count });
});
const described = computed(() => [`${id}-hint`, ...(props.problem ? [`${id}-problem`] : [])].join(" "));

watch(hits, () => {
  closed.value = false;
  marked.value = -1;
});

function move(by: 1 | -1): void {
  const count = found.value.length;
  if (!count) return;
  const from = open.value ? marked.value : -1;
  closed.value = false;
  marked.value = from < 0 ? (by > 0 ? 0 : count - 1) : (from + by + count) % count;
  void nextTick(() => document.getElementById(`${id}-${marked.value}`)?.scrollIntoView?.({ block: "nearest" }));
}

function take(hit: ConceptHit | undefined): void {
  if (hit && !props.busy) emit("choose", hit);
}

function escape(): void {
  if (!open.value) return emit("cancel");
  closed.value = true;
  marked.value = -1;
}

onMounted(() => input.value?.focus());
</script>

<template>
  <div class="concept-picker">
    <div class="field">
      <label :for="id">{{ t(`interpretation.picker.${conceptClass}`) }}</label>
      <input
        :id="id"
        ref="input"
        v-model="words"
        type="text"
        role="combobox"
        autocomplete="off"
        aria-autocomplete="list"
        :maxlength="MOST_SEARCHED"
        :aria-expanded="open ? 'true' : 'false'"
        :aria-controls="`${id}-list`"
        :aria-activedescendant="open && marked >= 0 ? `${id}-${marked}` : undefined"
        :aria-describedby="described"
        @keydown.down.prevent="move(1)"
        @keydown.up.prevent="move(-1)"
        @keydown.enter.prevent="take(open ? found[marked] : undefined)"
        @keydown.esc.prevent.stop="escape"
      />
    </div>
    <p :id="`${id}-hint`" class="field__hint">{{ t("interpretation.picker.hint") }}</p>
    <LoadingState v-if="searching" quiet :label="t('interpretation.picker.searching')" />
    <!-- mousedown held: the keyboard stays in the field, where a click on a hit would take it away -->
    <ul v-show="open" :id="`${id}-list`" class="concept-picker__list" role="listbox" :aria-label="t('interpretation.picker.list')" @mousedown.prevent>
      <li
        v-for="(hit, at) in found"
        :id="`${id}-${at}`"
        :key="hit.id"
        role="option"
        :aria-selected="at === marked ? 'true' : 'false'"
        @click="take(hit)"
      >
        <bdi :lang="foreign(hit)">{{ conceptName(hit) }}</bdi>
        <span v-if="hit.broader" class="concept-picker__fact">{{ t("interpretation.picker.broader", { label: hit.broader }) }}</span>
        <span v-if="!hit.confirmed" class="concept-picker__fact">{{ t("interpretation.picker.proposal") }}</span>
      </li>
    </ul>
    <!-- in the page from the start, so each count is read out -->
    <p class="concept-picker__status" role="status">{{ status }}</p>
    <div v-if="failure" class="field__error" role="alert">
      <AppIcon name="warning" /> <NoticeText :notice="failure" />
      <button type="button" class="btn btn-sm secondary" @click="input?.focus(), ask()">{{ t("states.retry") }}</button>
    </div>
    <p v-if="problem" :id="`${id}-problem`" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
    <button type="button" class="btn btn-sm secondary concept-picker__cancel" @click="emit('cancel')">
      {{ t("interpretation.picker.cancel") }}
    </button>
  </div>
</template>

<style scoped>
.concept-picker {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
}

.concept-picker p {
  margin: 0;
}

.concept-picker__list {
  max-block-size: 18rem;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  border: 1px solid var(--control-border);
  border-radius: var(--radius-sm);
  background: var(--surface);
  list-style: none;
}

.concept-picker__list li {
  display: grid;
  padding: var(--space-1);
  overflow-wrap: anywhere;
  cursor: pointer;
}

.concept-picker__list li:hover {
  background: var(--surface-subtle);
}

/* The one the arrows marked: an outline too, not the wash alone. */
.concept-picker__list li[aria-selected="true"] {
  background: var(--accent-wash);
  outline: 2px solid var(--focus);
  outline-offset: -2px;
}

.concept-picker__fact {
  color: var(--text-muted);
  font-size: var(--step--1);
}

/* Empty, it takes no room, but stays in the page. */
.concept-picker__status:empty {
  position: absolute;
}

.concept-picker__cancel {
  justify-self: start;
}
</style>
