<script setup lang="ts">
/**
 * The concept a refusal names (plan M3b H2): what it is called and how it stands, and the ways on from it - to merge
 * into it while it is open or confirmed, to tell the other apart by a qualifier, or to look at it and change it.
 */
import { computed, onMounted, ref } from "vue";

import { getConcept, type Concept } from "@/api";
import { isolate } from "@/bidi";
import AppIcon from "@/components/AppIcon.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import type { ConceptTarget } from "@/conceptDecisions";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";
import { failureNotice, type Notice } from "@/notice";

type Way = "merge" | "qualify" | "open";
const props = defineProps<{ conceptId: string; ways: Way[]; busy?: boolean }>();
const emit = defineEmits<{ merge: [target: ConceptTarget]; qualify: []; open: [] }>();

const concept = ref<Concept | null>(null);
const failure = ref<Notice | null>(null);
const mergeable = computed(() => props.ways.includes("merge") && ["confirmed", "proposed"].includes(concept.value?.state ?? ""));

async function load(): Promise<void> {
  failure.value = null;
  try {
    concept.value = await getConcept(props.conceptId);
  } catch (error) {
    failure.value = failureNotice(error, t("conceptReview.existing.loadFailed"));
  }
}

onMounted(load);
</script>

<template>
  <div class="concept-existing">
    <p v-if="concept">
      <bdi class="concept-existing__name" :lang="foreign(concept)">{{ conceptName(concept) }}</bdi>
      {{
        t("conceptReview.existing.facts", {
          kind: t(`interpretation.concepts.classes.${concept.concept_class}`),
          state: t(`conceptReview.existing.states.${concept.state}`),
        })
      }}
    </p>
    <p v-else-if="failure" class="field__error">
      <AppIcon name="warning" /> <NoticeText :notice="failure" />
      <button type="button" class="btn btn-sm secondary" @click="load">{{ t("states.retry") }}</button>
    </p>
    <LoadingState v-else :label="t('conceptReview.existing.loading')" />
    <div class="concept-existing__ways">
      <button v-if="concept && mergeable" type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" @click="!busy && emit('merge', concept)">
        {{ t("conceptReview.item.mergeInto", { name: isolate(conceptName(concept)) }) }}
      </button>
      <button v-if="ways.includes('qualify')" type="button" class="btn btn-sm secondary" @click="emit('qualify')">
        {{ t("conceptReview.existing.qualify") }}
      </button>
      <button v-if="ways.includes('open')" type="button" class="btn btn-sm secondary" @click="emit('open')">
        {{ t("conceptReview.existing.open") }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.concept-existing {
  display: grid;
  gap: var(--space-1);
  min-inline-size: 0;
}

.concept-existing p {
  margin: 0;
  overflow-wrap: anywhere;
}

.concept-existing__name {
  font-weight: 600;
}

.concept-existing__ways {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}
</style>
