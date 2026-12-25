<script setup lang="ts" generic="Hit extends { id: string }">
/**
 * Something to choose by its name (plan M3b H1; ConceptPicker, AuthorityPicker): a combobox with a list below it, after
 * the ARIA pattern - the keyboard stays in the field, the arrows walk the list, Enter takes the one marked, says what
 * is to be done where none is, and submits nothing, Escape closes the list, and once more lets the choice go. How many were found is said (`status`). What is
 * searched, and how a hit reads (the slot), is the caller's (wordSearch.ts): while it is `busy` nothing more is taken,
 * and where the choice was refused (`problem`) what was typed stays. What else may be done with the words (`beside`)
 * stands below the hits, no entry of the list.
 *
 * As a `field` of a form that stands in the page (WorkForm) it is required there, takes no keyboard as it appears, has
 * no way out of its own, and closes its list once something was chosen.
 */
import { computed, nextTick, onMounted, ref, useId, watch } from "vue";

import { MOST_SEARCHED } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import type { Notice } from "@/notice";

const props = withDefaults(defineProps<{
  /** What the field asks for, and what the list holds. */
  label: string;
  listLabel: string;
  /** What was found for the words as they are; null before an answer. */
  hits: Hit[] | null;
  status: string;
  searching: boolean;
  /** The search did not go through. */
  failure: Notice | null;
  busy?: boolean;
  problem?: Notice | null;
  /** The id of what else describes the field. */
  note?: string;
  /** It is a field of a form: the id its label and its fault go by, and whether it has one. */
  field?: { id: string; invalid: boolean };
  /** What is said of a hit at more length, below what names it: read out after its name, as its description. */
  about?: (hit: Hit) => string | null;
  /** The most signs the search takes. */
  most?: number;
}>(), { most: MOST_SEARCHED });
const emit = defineEmits<{ choose: [hit: Hit]; cancel: []; again: [] }>();
defineSlots<{ default: (scope: { hit: Hit }) => unknown; beside?: () => unknown }>();
const words = defineModel<string>({ required: true });

const own = useId();
const id = computed(() => props.field?.id ?? own);
const input = ref<HTMLInputElement | null>(null);
const box = ref<HTMLElement | null>(null);
// closed by Escape until an arrow or other words open it again
const closed = ref(false);
/** The place of the hit the arrows marked; -1: none. */
const marked = ref(-1);

const found = computed(() => props.hits ?? []);
const aboutOf = (hit: Hit) => props.about?.(hit) ?? null;
const open = computed(() => !closed.value && found.value.length > 0);
const described = computed(() => [`${id.value}-hint`, ...(props.note ? [props.note] : []), ...(props.problem ? [`${id.value}-problem`] : [])].join(" "));

watch(
  () => props.hits,
  () => {
    closed.value = false;
    marked.value = -1;
  },
);

/** A refusal comes into sight, the keyboard left where it is; who went on elsewhere is not taken back. */
watch(
  () => props.problem,
  async (problem) => {
    await nextTick();
    if (!problem || !box.value?.contains(document.activeElement)) return;
    document.getElementById(`${id.value}-problem`)?.scrollIntoView?.({ block: "nearest" });
  },
);

function move(by: 1 | -1): void {
  const count = found.value.length;
  if (!count) return;
  const from = open.value ? marked.value : -1;
  closed.value = false;
  marked.value = from < 0 ? (by > 0 ? 0 : count - 1) : (from + by + count) % count;
  void nextTick(() => document.getElementById(`${id.value}-${marked.value}`)?.scrollIntoView?.({ block: "nearest" }));
}

function take(hit: Hit | undefined): void {
  if (!hit || props.busy) return;
  if (props.field) closed.value = true;
  emit("choose", hit);
}

/** What an Enter that took nothing is answered with, until the status says something new. */
const answer = ref("");
watch([words, () => props.status], () => (answer.value = ""));
watch(marked, () => (answer.value = ""));

/** Enter takes the hit marked; none marked, it says what is to be done, or asks at once for what was typed. */
function enter(): void {
  if (open.value && marked.value >= 0) return take(found.value[marked.value]);
  if (props.busy) return;
  const say = (text: string) => (answer.value = sayAnew(answer.value || props.status, text));
  if (!words.value.trim()) say(t("interpretation.picker.typeFirst"));
  else if (open.value) say(t("interpretation.picker.markFirst"));
  else if (props.status) say(props.status);
  else if (!props.searching) emit("again");
}

function escape(): void {
  if (!open.value) return emit("cancel");
  closed.value = true;
  marked.value = -1;
}

const focus = () => input.value?.focus();
onMounted(() => {
  if (!props.field) focus();
});
defineExpose({ /** Brings the keyboard to the field. */ focus });
</script>

<template>
  <div ref="box" class="search-picker">
    <div class="field">
      <label :for="id">{{ label }}</label>
      <input
        :id="id"
        ref="input"
        v-model="words"
        type="text"
        role="combobox"
        autocomplete="off"
        aria-autocomplete="list"
        :aria-required="field ? 'true' : undefined"
        :aria-invalid="field?.invalid || undefined"
        :maxlength="most"
        :aria-expanded="open ? 'true' : 'false'"
        :aria-controls="`${id}-list`"
        :aria-activedescendant="open && marked >= 0 ? `${id}-${marked}` : undefined"
        :aria-describedby="described"
        @keydown.down.prevent="move(1)"
        @keydown.up.prevent="move(-1)"
        @keydown.enter.prevent="enter"
        @keydown.esc.prevent.stop="escape"
      />
    </div>
    <p :id="`${id}-hint`" class="field__hint">{{ t("interpretation.picker.hint") }}</p>
    <!-- at the field, not after the list: a small screen shows both -->
    <p v-if="problem" :id="`${id}-problem`" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="problem" /></p>
    <LoadingState v-if="searching" quiet :label="t('interpretation.picker.searching')" />
    <!-- mousedown held: the keyboard stays in the field, where a click on a hit would take it away -->
    <ul v-show="open" :id="`${id}-list`" class="search-picker__list" role="listbox" :aria-label="listLabel" @mousedown.prevent>
      <li
        v-for="(hit, at) in found"
        :id="`${id}-${at}`"
        :key="hit.id"
        role="option"
        :aria-selected="at === marked ? 'true' : 'false'"
        :aria-labelledby="aboutOf(hit) ? `${id}-${at}-name` : undefined"
        :aria-describedby="aboutOf(hit) ? `${id}-${at}-about` : undefined"
        @click="take(hit)"
      >
        <div :id="`${id}-${at}-name`" class="search-picker__name"><slot :hit="hit" /></div>
        <span v-if="aboutOf(hit)" :id="`${id}-${at}-about`" class="search-picker__fact">{{ aboutOf(hit) }}</span>
      </li>
    </ul>
    <!-- in the page from the start, so each count is read out -->
    <p class="search-picker__status" role="status">{{ answer || status }}</p>
    <slot name="beside" />
    <div v-if="failure" class="field__error" role="alert">
      <AppIcon name="warning" /> <NoticeText :notice="failure" />
      <button type="button" class="btn btn-sm secondary" @click="input?.focus(), emit('again')">{{ t("states.retry") }}</button>
    </div>
    <button v-if="!field" type="button" class="btn btn-sm secondary search-picker__cancel" @click="emit('cancel')">
      {{ t("interpretation.picker.cancel") }}
    </button>
  </div>
</template>

<style scoped>
.search-picker {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
  overflow-wrap: anywhere;
}

.search-picker p {
  margin: 0;
}

.search-picker__list {
  max-block-size: 18rem;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  border: 1px solid var(--control-border);
  border-radius: var(--radius-sm);
  background: var(--surface);
  list-style: none;
}

.search-picker__name {
  display: grid;
}

.search-picker__list li {
  display: grid;
  padding: var(--space-1);
  overflow-wrap: anywhere;
  cursor: pointer;
}

.search-picker__list li:hover {
  background: var(--surface-subtle);
}

/* The one the arrows marked: an outline too, not the wash alone. */
.search-picker__list li[aria-selected="true"] {
  background: var(--accent-wash);
  outline: 2px solid var(--focus);
  outline-offset: -2px;
}

.search-picker :deep(.search-picker__fact) {
  color: var(--text-muted);
  font-size: var(--step--1);
}

/* Empty, it takes no room, but stays in the page. */
.search-picker__status:empty {
  position: absolute;
}

.search-picker__cancel {
  justify-self: start;
}
</style>
