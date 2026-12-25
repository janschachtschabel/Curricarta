<script setup lang="ts">
/**
 * The other entry that is the same as the concept already (plan M3c D4; refusal `exact_match_exists`): read at the
 * concept the refusal names - one merged into this one, it may be -, to be rejected here, so that the first decision
 * can go through. A merge may have left two; of them too, only one can hold.
 */
import { computed, onMounted, shallowRef, useId } from "vue";

import { getConceptAlignments, type Alignment, type AlignmentSystem, type ConceptAlignments } from "@/api";
import { EXACT } from "@/alignmentWords";
import AlignmentEntry from "@/components/AlignmentEntry.vue";
import AppIcon from "@/components/AppIcon.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import { t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";
import { statusOf } from "@/reviewStatus";

const props = defineProps<{ rival: { alignment: string; concept: string }; system: AlignmentSystem; /** The id of the row's heading. */ heading: string; busy: boolean }>();
/** `at`: the concept it is read at. */
const emit = defineEmits<{ reject: [alignment: Alignment, at: string] }>();

const id = useId();

const concept = shallowRef<ConceptAlignments | null>(null);
const failure = shallowRef<Notice | null>(null);
const rivals = computed(() =>
  (concept.value?.alignments ?? []).filter(
    ({ id: one, system, relation, review_status }) =>
      one === props.rival.alignment || (system === props.system && relation === EXACT && statusOf(review_status) === "confirmed"),
  ),
);

async function load(): Promise<void> {
  failure.value = null;
  try {
    concept.value = await getConceptAlignments(props.rival.concept);
  } catch (error) {
    failure.value = failureNotice(error, t("alignments.rival.loadFailed"));
  }
}

onMounted(load);
</script>

<template>
  <div class="alignment-rival" data-test="alignment-rival">
    <div v-if="failure" class="field__error" role="alert">
      <AppIcon name="warning" /> <NoticeText :notice="failure" />
      <button type="button" class="btn btn-sm secondary" @click="load">{{ t("states.retry") }}</button>
    </div>
    <LoadingState v-else-if="!concept" quiet :label="t('alignments.rival.loading')" />
    <p v-else-if="!rivals.length">{{ t("alignments.rival.gone") }}</p>
    <template v-else>
      <h4>{{ t("alignments.rival.heading") }}</h4>
      <p v-if="rivals.length > 1">{{ t("alignments.item.oneExact") }}</p>
      <ul>
        <li v-for="one in rivals" :key="one.id">
          <AlignmentEntry
            :system="one.system"
            :iri="one.target.iri"
            :label="one.target.label"
            :version="one.target.version"
            :name-id="`${id}-${one.id}-name`"
            :introduction="concept.introductions?.[one.id]"
            :relation="one.relation"
          />
          <button
            :id="`${id}-${one.id}`"
            type="button"
            class="btn btn-sm secondary"
            :aria-disabled="busy || undefined"
            :aria-labelledby="`${id}-${one.id} ${id}-${one.id}-name ${heading}`"
            @click="!busy && emit('reject', one, concept.id)"
          >
            {{ t("alignments.rival.reject") }}
          </button>
        </li>
      </ul>
    </template>
  </div>
</template>

<style scoped>
.alignment-rival,
.alignment-rival ul,
.alignment-rival li {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  min-inline-size: 0;
}

.alignment-rival h4,
.alignment-rival p {
  margin: 0;
}

.alignment-rival ul {
  margin: 0;
  padding: 0;
  list-style: none;
}
</style>
