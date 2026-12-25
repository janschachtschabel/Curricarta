<script setup lang="ts">
/**
 * An entry of the authority data to choose by its name (plan M3c D4; SearchPicker), in the system a concept is to be
 * aligned in. Wikidata and the GND are searched by the beginning of a name, which is said below the field. Entries of
 * one name are told apart by their description, a few words of Wikipedia's (PickerIntroductions) and their id; what it
 * is linked with is the caller's, and so are the words where it keeps them (`v-model`): found again as the search opens.
 */
import { computed, onMounted, useId } from "vue";

import { MOST_ENTRIES, findEntries, type AlignedClass, type AlignmentSystem, type AuthorityEntry, type Introduction } from "@/api";
import { isolate } from "@/bidi";
import PickerIntroductions from "@/components/PickerIntroductions.vue";
import SearchPicker from "@/components/SearchPicker.vue";
import { t } from "@/i18n/de";
import { quoted } from "@/interpretationWords";
import { shortIntroduction } from "@/introductionWords";
import { useWordSearch } from "@/wordSearch";

const props = defineProps<{ system: AlignmentSystem; /** Of what is to be aligned. */ conceptClass: AlignedClass }>();
const emit = defineEmits<{ choose: [entry: AuthorityEntry]; cancel: [] }>();

const words = defineModel<string>({ default: "" });
const { hits, searching, failure, ask } = useWordSearch(words, (asked) => findEntries(props.system, asked, props.conceptClass), t("alignments.picker.failed"));
const byBeginning = computed(() => props.system !== "esco");
const noteId = useId();
const status = computed(() => {
  const count = hits.value?.length;
  if (count === undefined) return "";
  if (!count) return t(byBeginning.value ? "alignments.picker.foundNoneByBeginning" : "alignments.picker.foundNone");
  return t(count < MOST_ENTRIES ? "alignments.picker.found" : "alignments.picker.foundMost", { count });
});
onMounted(() => void (words.value && ask()));
/** An id a person can read; that of ESCO is an address. */
const shownId = (entry: AuthorityEntry) => entry.code ?? (props.system === "esco" ? null : entry.id);
/** A few words of it, their article and licence with them. */
const saidOf = ({ title, text, license }: Introduction) =>
  t("alignments.introduction.short", { text: isolate(shortIntroduction(text)), title: quoted(title), license });
</script>

<template>
  <SearchPicker
    v-model="words"
    :label="t('alignments.picker.label', { system: t(`alignments.systems.${system}`) })"
    :list-label="t('alignments.picker.list')"
    :hits="hits"
    :status="status"
    :searching="searching"
    :failure="failure"
    :note="byBeginning ? noteId : undefined"
    @choose="emit('choose', $event)"
    @cancel="emit('cancel')"
    @again="ask()"
  >
    <template #default="{ hit }">
      <bdi>{{ hit.label }}</bdi>
      <bdi v-if="hit.description" class="search-picker__fact">{{ hit.description }}</bdi>
      <span v-if="hit.introduction" class="search-picker__fact">{{ saidOf(hit.introduction) }}</span>
      <span v-if="hit.ambiguous" class="search-picker__fact">{{ t("alignments.picker.ambiguous") }}</span>
      <bdi v-if="shownId(hit)" class="search-picker__fact">{{ shownId(hit) }}</bdi>
    </template>
    <template v-if="byBeginning" #beside>
      <PickerIntroductions :entries="hits ?? []" />
      <p :id="noteId" class="field__hint authority-picker__note">{{ t("alignments.picker.byBeginning") }}</p>
    </template>
  </SearchPicker>
</template>

<style scoped>
.authority-picker__note {
  margin: 0;
}
</style>
