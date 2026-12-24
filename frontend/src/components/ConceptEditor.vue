<script setup lang="ts">
/**
 * One concept read and changed without deciding on it (plan M3b H2; backend PATCH /api/v1/concepts/{id}): one
 * document's proposal, or a confirmed concept, whose address stays. Beside the fields what else it is called, the
 * names it had before among them - the server tells those to the editors alone. Only what was changed is sent. One
 * turned down or merged is not changed: it offers the way back instead. Read again after a refusal, it keeps what
 * was typed.
 */
import { computed, onMounted, ref, useId } from "vue";

import { getConcept, type Concept } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import ConceptExisting from "@/components/ConceptExisting.vue";
import ConceptEditorForm from "@/components/ConceptEditorForm.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import NoticeText from "@/components/NoticeText.vue";
import type { ConceptActs, ConceptTarget, Refused } from "@/conceptDecisions";
import type { ProposalFacts } from "@/conceptProposals";
import { t } from "@/i18n/de";
import { conceptName, foreign } from "@/interpretationWords";
import { failureNotice, type Notice } from "@/notice";

const props = defineProps<{ conceptId: string; facts: ProposalFacts; acts: ConceptActs }>();
const emit = defineEmits<{ close: []; dirty: [dirty: boolean] }>();

const id = useId();
const concept = ref<Concept | null>(null);
const failure = ref<Notice | null>(null);
const refused = ref<Refused | null>(null);
const busy = ref(false);
const form = ref<InstanceType<typeof ConceptEditorForm> | null>(null);

const names = computed(() => {
  const of = (...roles: string[]) => concept.value?.names.filter(({ role }) => roles.includes(role)) ?? [];
  return ([["names", of("alt")], ["former", of("hidden", "ambiguous")]] as const).filter(([, found]) => found.length);
});
/** The names the server refused it for: another concept to tell apart from, or to merge into. */
const twin = computed(() => (["concept_exists", "proposal_exists"].includes(refused.value?.code ?? "") ? refused.value?.concepts[0] : undefined));

async function load(): Promise<void> {
  failure.value = null;
  try {
    concept.value = await getConcept(props.conceptId);
  } catch (error) {
    concept.value = null;
    failure.value = failureNotice(error, t("conceptReview.editor.loadFailed"));
  }
}

/** Does `act` and closes; refused, it says why, on the concept as it stands by then. */
async function run(act: (now: Concept) => Promise<Refused | null>): Promise<void> {
  if (busy.value || !concept.value) return;
  busy.value = true;
  refused.value = null;
  const answer = await act(concept.value);
  if (answer && !form.value?.atField(answer)) {
    if (!twin.value) await load();
    refused.value = answer;
  }
  busy.value = false;
  if (!answer) emit("close");
}

const merge = (target: ConceptTarget) => run((now) => props.acts.merge([now], now, target));

onMounted(load);
</script>

<template>
  <div class="concept-editor" data-test="concept-editor">
    <ErrorState v-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="load" />
    <LoadingState v-else-if="!concept" :label="t('conceptReview.editor.loading')" />
    <template v-else>
      <p v-if="concept.state !== 'merged'" class="field__hint">{{ t(`conceptReview.editor.${concept.state}`) }}</p>
      <p v-else>
        {{ t("conceptReview.editor.merged") }}
        <bdi v-if="concept.merged_into" :lang="foreign(concept.merged_into)">{{ conceptName(concept.merged_into) }}</bdi>
      </p>
      <dl v-if="concept.iri || concept.definition || names.length" class="facts">
        <div v-if="concept.iri">
          <dt>{{ t("conceptReview.editor.address") }}</dt>
          <dd>{{ concept.iri }}</dd>
        </div>
        <div v-if="concept.definition">
          <dt>{{ t("conceptReview.editor.definition") }}</dt>
          <dd :lang="foreign(concept)">{{ concept.definition }}</dd>
        </div>
        <div v-for="[kind, found] in names" :key="kind">
          <dt>{{ t(`conceptReview.editor.${kind}`) }}</dt>
          <dd>
            <ul class="concept-editor__names">
              <li v-for="name in found" :key="`${name.role} ${name.language} ${name.label}`">
                <bdi :lang="foreign(name)">{{ name.label }}</bdi>
              </li>
            </ul>
          </dd>
        </div>
      </dl>
      <ConceptEditorForm
        v-if="concept.state === 'proposed' || concept.state === 'confirmed'"
        ref="form"
        :prefix="id"
        :concept="concept"
        :facts="facts"
        :busy="busy"
        @save="(fields) => run((now) => acts.change(now, fields))"
        @dirty="emit('dirty', $event)"
      />
      <button v-else-if="concept.state === 'merged'" type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" @click="run(acts.split)">
        {{ t("conceptReview.editor.split") }}
      </button>
      <button v-else type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" @click="run(acts.reopen)">
        {{ t("conceptReview.editor.reopen") }}
      </button>
      <p v-if="refused" class="field__error" role="alert"><AppIcon name="warning" /> <NoticeText :notice="refused.notice" /></p>
      <ConceptExisting v-if="twin" :key="twin" :concept-id="twin" :ways="['merge', 'qualify']" :busy="busy" @merge="merge" @qualify="form?.toQualifier()" />
    </template>
    <button type="button" class="btn btn-sm secondary" @click="emit('close')">{{ t("conceptReview.editor.close") }}</button>
  </div>
</template>

<style scoped>
.concept-editor {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
  min-inline-size: 0;
  padding-inline-start: var(--space-2);
  border-inline-start: 2px solid var(--border);
}

.concept-editor p {
  margin: 0;
  overflow-wrap: anywhere;
}

.concept-editor__names {
  margin: 0;
  padding: 0;
  list-style: none;
}
</style>
