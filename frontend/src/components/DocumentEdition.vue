<script setup lang="ts">
/**
 * A document's work and edition, on its page (plan M1 9.10, Paket 9d1 N5; plan M3a B2): its work, IRI, revision,
 * when it was frozen and the edition it supersedes as they stand - what is not there said as such; its issuer and
 * edition stand among its facts (DocumentFacts) -, with the other
 * revisions of its IRI (RevisionList). Until it is frozen its owner and the editors change its title, issuer and
 * edition (DocumentMetaForm) and the edition it supersedes (SupersedesForm); an editor sets its work while it has
 * no IRI (WorkForm), another than the one it has once a button asks for it. They are told where the work is of another
 * country than the curriculum (plan M4 A4). A change saved below has the page read the document again
 * (`changed`). A work set is said here, the work form going with it; the keyboard it held, left on nothing as the
 * form goes, is taken to the button that opened it, else to the section's heading.
 */
import { computed, nextTick, ref, watch } from "vue";

import type { CurriculumDocument } from "@/api";
import AppIcon from "@/components/AppIcon.vue";
import DocumentMetaForm from "@/components/DocumentMetaForm.vue";
import RevisionList from "@/components/RevisionList.vue";
import SupersedesForm from "@/components/SupersedesForm.vue";
import WorkForm from "@/components/WorkForm.vue";
import { elsewhereText, isElsewhere, supersededWords, workWords } from "@/documentMeta";
import { focusIsFree } from "@/focusRescue";
import { momentFormat, t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { isEditor } from "@/session";

const props = defineProps<{ document: CurriculumDocument }>();
const emit = defineEmits<{ changed: [] }>();

const open = computed(() => props.document.frozen_at === null);
const mayChange = computed(() => open.value && (props.document.own || isEditor()));
const maySetWork = computed(() => open.value && isEditor() && props.document.iri === null);
const changing = ref(false); // another work in the place of the one it has
const setsWork = computed(() => maySetWork.value && (props.document.work === null || changing.value));
const doubt = computed(() => {
  const { regions, work } = props.document;
  return mayChange.value && isElsewhere(props.document) ? elsewhereText(regions, work, isEditor() ? "page" : "owner") : "";
});
const supersedes = computed(() =>
  props.document.supersedes ? supersededWords(props.document.supersedes) : t("documents.page.edition.none"),
);
const heading = ref<HTMLElement | null>(null);
const workForm = ref<InstanceType<typeof WorkForm> | null>(null);
const change = ref<HTMLElement | null>(null);
const status = ref("");

function workSaved(): void {
  changing.value = false;
  status.value = sayAnew(status.value, t("documents.page.edition.workSaved"));
  emit("changed");
}

/** Refused as it stands by now: with a work another set the form stays, and says so. */
function workClosed(): void {
  changing.value = true;
  emit("changed");
}

// Run before the page changes: whether the keyboard was in the work form is noted while the form is still there
watch([setsWork, changing], async ([now], [was, opened]) => {
  if (now || !was) return;
  const form: unknown = workForm.value?.$el;
  const held = form instanceof Element && form.contains(document.activeElement);
  await nextTick();
  if (held && focusIsFree()) ((opened && change.value) || heading.value)?.focus();
});
</script>

<template>
  <section class="edition" aria-labelledby="document-edition">
    <!-- tabindex -1: where the keyboard goes once the work form went with the work set -->
    <h2 id="document-edition" ref="heading" tabindex="-1">{{ t("documents.page.edition.heading") }}</h2>
    <dl class="facts">
      <dt>{{ t("documents.page.edition.workHeading") }}</dt>
      <dd>{{ document.work ? workWords(document.work) : t("documents.page.edition.none") }}</dd>
      <dt>{{ t("documents.page.edition.iri") }}</dt>
      <dd>{{ document.iri || t("documents.page.edition.noIri") }}</dd>
      <dt>{{ t("documents.page.edition.revision") }}</dt>
      <dd>{{ document.revision }}</dd>
      <template v-if="document.frozen_at">
        <dt>{{ t("documents.page.edition.frozen") }}</dt>
        <dd><time :datetime="document.frozen_at">{{ momentFormat.format(new Date(document.frozen_at)) }}</time></dd>
      </template>
      <dt>{{ t("documents.page.edition.supersedes") }}</dt>
      <dd>{{ supersedes }}</dd>
    </dl>
    <p v-if="doubt" class="edition__doubt"><AppIcon name="warning" /> <span>{{ doubt }}</span></p>
    <button v-if="maySetWork && !setsWork" ref="change" type="button" class="btn secondary btn-sm edition__change" data-test="work-change" @click="changing = true">
      {{ t("documents.page.edition.workChange") }}
    </button>
    <WorkForm v-if="setsWork" ref="workForm" :document="document" @saved="workSaved" @changed="workClosed" @cancel="changing = false" />
    <RevisionList v-if="document.iri" :document="document" />
    <DocumentMetaForm v-if="mayChange" :document="document" @changed="emit('changed')" />
    <SupersedesForm v-if="mayChange" :document="document" @changed="emit('changed')" />
    <!-- always in the section, so a screen reader hears what a form said before it went -->
    <p class="visually-hidden edition__status" role="status">{{ status }}</p>
  </section>
</template>

<style scoped>
.edition {
  display: grid;
  gap: var(--space-3);
  align-content: start;
}

.edition__change {
  justify-self: start;
}

.edition__doubt {
  display: flex;
  gap: var(--space-1);
  align-items: start;
  margin: 0;
  max-width: var(--reading-width);
}

.edition h2,
.edition .facts {
  margin: 0;
}
</style>
