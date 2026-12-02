<script setup lang="ts">
/**
 * The rows a rule names in one role (plan M3a I; RuleForm.vue), or an assessment assesses (AssessmentForm.vue): the
 * ones chosen, each a box to let it go, then a search that narrows what may be chosen to at most MOST_SHOWN boxes, and
 * how many more match. A document of hundreds of nodes so puts a few boxes on the page, not all of them. A row chosen
 * that no list offers - a statement - stays chosen under its own words; one that is named nowhere any more, gone
 * meanwhile, under the words it last had, said so, to be let go. A box pressed moves to the other list, the
 * keyboard to the search, and a status line says what was chosen or let go. An Enter in the search is held: it would
 * submit the form. A problem the server names stands below, tied to the search, where the keyboard goes for
 * it (`controlId`).
 */
import { computed, nextTick, reactive, ref, useId, watch } from "vue";

import AppIcon from "@/components/AppIcon.vue";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";

const props = defineProps<{
  label: string;
  /** What may be chosen. */
  targets: readonly { id: string; label: string }[];
  /** What is held as read: its words, where no target names it. */
  held: readonly { id: string; label: string | null }[];
  hint?: string;
  error?: string | null;
  controlId?: string;
}>();
const model = defineModel<string[]>({ required: true });

const MOST_SHOWN = 20;
const ownId = useId();
const id = props.controlId ?? ownId;
const query = ref("");
const said = ref("");

// the words last read of each row, for one named nowhere any more
const lastNamed = reactive(new Map<string, string>());
const named = computed(() => new Map([...props.held, ...props.targets].map((one) => [one.id, one.label ?? t("documents.page.rules.unnamedRow")])));
watch(named, (now) => now.forEach((label, row) => lastNamed.set(row, label)), { immediate: true });

const labelOf = (target: string): string =>
  named.value.get(target) ??
  t("documents.page.rules.offeredNoMore", { label: lastNamed.get(target) ?? t("documents.page.rules.unnamedRow") });
const chosen = computed(() => model.value.map((target) => ({ id: target, label: labelOf(target) })));
const matching = computed(() => {
  const words = query.value.trim().toLocaleLowerCase("de");
  return props.targets.filter((target) => !model.value.includes(target.id) && target.label.toLocaleLowerCase("de").includes(words));
});
const shown = computed(() => matching.value.slice(0, MOST_SHOWN));
const more = computed(() => matching.value.length - shown.value.length);
const described = computed(() => [props.hint ? `${id}-hint` : "", `${id}-more`, props.error ? `${id}-error` : ""].filter(Boolean).join(" "));

// the box pressed moves from one list to the other: the keyboard stays in the field, at its search
async function choose(target: string, on: boolean): Promise<void> {
  const label = labelOf(target);
  model.value = on ? [...model.value, target] : model.value.filter((one) => one !== target);
  said.value = sayAnew(said.value, t(on ? "documents.page.rules.chosenSaid" : "documents.page.rules.releasedSaid", { label }));
  await nextTick();
  document.getElementById(id)?.focus();
}
</script>

<template>
  <fieldset class="rule-targets">
    <legend>{{ label }}</legend>
    <p v-if="hint" :id="`${id}-hint`" class="field__hint">{{ hint }}</p>
    <ul v-if="chosen.length" class="rule-targets__list" data-test="targets-chosen">
      <li v-for="(each, index) in chosen" :key="each.id" class="field checkbox-field">
        <input :id="`${id}-chosen-${index}`" type="checkbox" checked @change="choose(each.id, false)" />
        <label :for="`${id}-chosen-${index}`"><bdi>{{ each.label }}</bdi></label>
      </li>
    </ul>
    <p v-else class="field__hint">{{ t("documents.page.rules.noneChosen") }}</p>
    <div class="field">
      <label :for="id">{{ t("documents.page.rules.search") }}</label>
      <input
        :id="id"
        v-model="query"
        type="search"
        autocomplete="off"
        :aria-invalid="error ? true : undefined"
        :aria-describedby="described"
        @keydown.enter.prevent
      />
    </div>
    <ul class="rule-targets__list" data-test="targets-offered">
      <li v-for="(each, index) in shown" :key="each.id" class="field checkbox-field">
        <input :id="`${id}-offered-${index}`" type="checkbox" @change="choose(each.id, true)" />
        <label :for="`${id}-offered-${index}`"><bdi>{{ each.label }}</bdi></label>
      </li>
    </ul>
    <p :id="`${id}-more`" class="field__hint" aria-live="polite">
      {{ more > 0 ? t("documents.page.rules.moreMatch", { count: more }) : targets.length && !shown.length ? t("documents.page.rules.noMatch") : "" }}
    </p>
    <p v-if="error" :id="`${id}-error`" class="field__error"><AppIcon name="warning" /> {{ error }}</p>
    <!-- always in the page, so a screen reader hears each choice -->
    <p class="rule-targets__status" role="status">{{ said }}</p>
  </fieldset>
</template>

<style scoped>
.rule-targets {
  margin: 0;
  padding: 0;
  border: 0;
  min-inline-size: 0;
  display: grid;
  gap: var(--space-1);
}

.rule-targets legend {
  padding: 0;
  font-size: var(--step--1);
  font-weight: 500;
}

.rule-targets__list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.rule-targets__list label {
  overflow-wrap: anywhere;
}

.rule-targets .field__hint:empty {
  display: none;
}

.rule-targets__status {
  margin: 0;
}

/* Empty, it takes no room, but stays in the page. */
.rule-targets__status:empty {
  position: absolute;
}
</style>
