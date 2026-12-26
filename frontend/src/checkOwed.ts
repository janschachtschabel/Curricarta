// Whether a document's last check still holds (plan M4; DocumentFreeze.vue): the document names the check alone, the
// editors' list how the document stands. So the question that cannot be taken back is not asked for nothing.
import { ref, watch } from "vue";

import { listSettling, type CurriculumDocument } from "@/api";
import { isEditor } from "@/session";

/** `owed`: true or false as far as it is known; null where the list does not tell it, or a job may still change it. */
export function useCheckOwed(document: () => CurriculumDocument) {
  const owed = ref<boolean | null>(null);
  let round = 0;

  async function look(): Promise<void> {
    const mine = ++round;
    const { id, frozen_at, checked_run } = document();
    if (!isEditor() || frozen_at !== null || !checked_run) {
      owed.value = frozen_at === null && checked_run === null ? true : null;
      return;
    }
    const state = await listSettling({ documents: [id], proposals: false }).then(
      ({ entries }) => entries.find((one) => one.id === id)?.state,
      () => undefined,
    );
    if (mine !== round) return;
    owed.value = state === "check_owed" ? true : state === "ready" || state === "violations" ? false : null;
  }
  watch([document, isEditor], look, { immediate: true });

  return { owed, look };
}
