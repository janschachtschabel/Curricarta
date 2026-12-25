<script setup lang="ts">
/**
 * The document page's editor sections, in their order: what its specifications are and where they apply
 * (DocumentScope, plan M3a H1), its rules (DocumentRules, plan M3a I) and its assessments (DocumentAssessments,
 * plan M3a J). A draft open in any of them is asked about once before the page goes (leaveGuard.ts), in the
 * section's own words while one section holds a draft and in the page's where several do; the page hears which
 * sections hold one (`drafts`, by their headings: the freeze asks about them too). A document the page knows frozen -
 * by the freeze, or a reading that finds it so - the sections only show from then on, and read again. A new section is
 * one entry in SECTIONS and one in the template.
 */
import { computed, reactive, ref, watch } from "vue";

import ConfirmDialog from "@/components/ConfirmDialog.vue";
import DocumentAssessments from "@/components/DocumentAssessments.vue";
import DocumentRules from "@/components/DocumentRules.vue";
import DocumentScope from "@/components/DocumentScope.vue";
import { t } from "@/i18n/de";
import { useLeaveGuard } from "@/leaveGuard";

const props = defineProps<{ documentId: string; sector: string; refresh: number; frozen: boolean; reader: boolean }>();
const emit = defineEmits<{ drafts: [headings: string[]] }>();

// each section's heading, and its words for its own draft, in the order the page shows them
const SECTIONS = {
  scope: { heading: "documents.page.scope.heading", leave: "documents.page.scope.leave.message" },
  rules: { heading: "documents.page.rules.heading", leave: "documents.page.rules.leave" },
  assessments: { heading: "documents.page.assessments.heading", leave: "documents.page.assessments.leave" },
} as const;
type Section = keyof typeof SECTIONS;

const drafts = reactive<Record<Section, boolean>>({ scope: false, rules: false, assessments: false });

const open = computed(() => (Object.keys(SECTIONS) as Section[]).filter((section) => drafts[section]));
const { leaving, answer } = useLeaveGuard(() => open.value.length > 0);
const leaveMessage = computed(() =>
  open.value.length === 1 ? t(SECTIONS[open.value[0]].leave) : t("documents.page.leaveSeveral"),
);
// at once too: a page shown anew holds none
watch(open, (now) => emit("drafts", now.map((section) => t(SECTIONS[section].heading))), { immediate: true });

// frozen: the sections are read again, each once
const frozenRead = ref(0);
watch(
  () => props.frozen,
  () => frozenRead.value++,
);
const reading = computed(() => props.refresh + frozenRead.value);
</script>

<template>
  <DocumentScope class="document__section" :document-id="documentId" :sector="sector" :refresh="reading" :frozen="frozen" :reader="reader"
    @dirty="drafts.scope = $event" />
  <DocumentRules class="document__section" :document-id="documentId" :refresh="reading" :frozen="frozen" :reader="reader"
    @dirty="drafts.rules = $event" />
  <DocumentAssessments class="document__section" :document-id="documentId" :sector="sector" :refresh="reading"
    :frozen="frozen" :reader="reader" @dirty="drafts.assessments = $event" />
  <ConfirmDialog v-if="leaving" :title="t('documents.page.scope.leave.title')" :message="leaveMessage"
    :confirm-label="t('documents.page.scope.leave.confirm')" :cancel-label="t('documents.page.scope.leave.cancel')"
    @confirm="answer(true)" @cancel="answer(false)" />
</template>

<style scoped>
/* as the page's other sections (DocumentView.vue) */
.document__section {
  margin-block-start: var(--space-4);
}
</style>
