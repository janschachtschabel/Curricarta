<script setup lang="ts">
/**
 * One concept read and changed without deciding on it (plan M3b H2; backend PATCH /api/v1/concepts/{id}): one
 * document's proposal, or a confirmed concept, whose address stays. Beside the fields the names it had before -
 * the server tells those to the editors alone. Only what was changed is sent. One
 * turned down or merged is not changed: it offers the way back instead. Read again after a refusal, it keeps what
 * was typed.
 */
import { computed, nextTick, onMounted, ref, useId } from "vue";

import { getConcept, type Concept, type ConceptFields } from "@/api";
import ConceptExisting from "@/components/ConceptExisting.vue";
import ConceptEditorForm from "@/components/ConceptEditorForm.vue";
import ConceptRefusal from "@/components/ConceptRefusal.vue";
import ErrorState from "@/components/ErrorState.vue";
import LoadingState from "@/components/LoadingState.vue";
import type { ConceptActs } from "@/conceptDecisions";
import { FIELDS } from "@/conceptDraft";
import type { ProposalFacts } from "@/conceptProposals";
import { afterLooking, type ConceptTarget, type Refused } from "@/conceptRefusals";
import { focusIsFree } from "@/focusRescue";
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

const former = computed(() => concept.value?.names.filter(({ role }) => role === "hidden" || role === "ambiguous") ?? []);
const attempt = ref(0);
/** The concept of the same name a refusal named: to tell apart from, or to merge into. */
const twin = ref<string | null>(null);
const box = ref<HTMLElement | null>(null);

async function load(): Promise<void> {
  failure.value = null;
  try {
    concept.value = await getConcept(props.conceptId);
  } catch (error) {
    if (concept.value) return; // what is shown stays, with what was typed
    failure.value = failureNotice(error, t("conceptReview.editor.loadFailed"));
  }
}

/** Does `act` and closes; refused, it says why, on the concept as it stands by then. */
async function run(act: (now: Concept) => Promise<Refused | null>): Promise<void> {
  if (busy.value || !concept.value) return;
  busy.value = true;
  const answer = await act(concept.value);
  if (!answer) {
    busy.value = false;
    return emit("close");
  }
  attempt.value += 1;
  const placed = form.value?.atField(answer) ?? false;
  const named = answer.code === "concept_exists" || answer.code === "proposal_exists" ? answer.concepts[0] : null;
  twin.value = named ?? (placed || answer.target ? null : twin.value);
  if (!named && !placed) await load();
  refused.value = placed ? null : answer;
  busy.value = false;
  await nextTick();
  if (!placed && focusIsFree()) box.value?.focus();
}

/** Another step than a change, once it is known what became of the one before. */
const step = (act: (now: Concept) => Promise<Refused | null>) => run((now) => afterLooking(refused.value, () => act(now)));
const merge = (target: ConceptTarget) => step((now) => props.acts.merge([now], now, target));

/** Where a step before took effect after all, the change goes on from there, if anything of it is left. */
const save = (fields: Partial<ConceptFields>) =>
  run(async (now) => {
    const again = refused.value?.again;
    const looked = again ? await again() : null;
    if (looked?.again) return looked;
    if (!again || looked) return props.acts.change(now, fields);
    await load();
    const { value } = concept;
    const left = value?.state === now.state && FIELDS.some((field) => field in fields && fields[field] !== value[field]);
    return left ? props.acts.change(value, fields) : null;
  });

const again = () => run(() => refused.value?.again?.() ?? Promise.resolve(null));

onMounted(load);
</script>

<template>
  <div ref="box" class="concept-editor" data-test="concept-editor" tabindex="-1">
    <ErrorState v-if="failure" :message="failure.text" :reason="failure.reason" :explanation="failure.explanation" @retry="load" />
    <LoadingState v-else-if="!concept" :label="t('conceptReview.editor.loading')" />
    <template v-else>
      <p v-if="concept.state !== 'merged'" class="field__hint">{{ t(`conceptReview.editor.${concept.state}`) }}</p>
      <p v-else>
        {{ t("conceptReview.editor.merged") }}
        <bdi v-if="concept.merged_into" :lang="foreign(concept.merged_into)">{{ conceptName(concept.merged_into) }}</bdi>
      </p>
      <dl v-if="concept.iri || former.length" class="facts">
        <div v-if="concept.iri">
          <dt>{{ t("conceptReview.editor.address") }}</dt>
          <dd>{{ concept.iri }}</dd>
        </div>
        <div v-if="former.length">
          <dt>{{ t("conceptReview.editor.former") }}</dt>
          <dd>
            <ul class="concept-editor__names">
              <li v-for="name in former" :key="`${name.role} ${name.language} ${name.label}`">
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
        @save="save"
        @dirty="emit('dirty', $event)"
      />
      <button v-else-if="concept.state === 'merged'" type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" @click="step(acts.split)">
        {{ t("conceptReview.editor.split") }}
      </button>
      <button v-else type="button" class="btn btn-sm secondary" :aria-disabled="busy || undefined" @click="step(acts.reopen)">
        {{ t("conceptReview.editor.reopen") }}
      </button>
      <ConceptRefusal v-if="refused" :refused="refused" :attempt="attempt" :busy="busy" @again="again" />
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
