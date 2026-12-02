// The rows a form's draft may name, in words (plan M3a L; RuleForm.vue, AssessmentForm.vue): by what was last read of
// each - a row offered no more, gone meanwhile, so keeps its words, said to be offered no more.
import { computed, reactive, watch } from "vue";

import { t } from "@/i18n/de";

/** Names a row by its id; `read`: the rows as read now, offered or held. */
export function useRowNames(read: () => readonly { id: string; label: string | null }[]): (row: string) => string {
  const last = reactive(new Map<string, string>());
  const named = computed(() => new Map(read().map((one) => [one.id, one.label ?? t("documents.page.rules.unnamedRow")])));
  watch(named, (now) => now.forEach((label, row) => last.set(row, label)), { immediate: true });
  return (row) =>
    named.value.get(row) ?? t("documents.page.rules.offeredNoMore", { label: last.get(row) ?? t("documents.page.rules.unnamedRow") });
}
