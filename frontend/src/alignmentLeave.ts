// What a page with decisions on alignments asks before it is left (plan M3c D4, M3d A2; leaveGuard.ts): an entry or a
// relation chosen and not saved, a decision being sent, one not known to be saved, and one whose way back goes with the
// page: later a concept's link is set anew on its own page, an occupation's, which has none, nowhere. The rows tell of the first three (AlignmentItem.vue), each by its key; of a decision being taken back,
// or not known to be, only the decision itself.
import { computed, ref, watch } from "vue";

import type { AlignmentDecision } from "@/alignmentDecisions";
import { t } from "@/i18n/de";
import { useLeaveGuard } from "@/leaveGuard";
import { useUnsavedParts } from "@/unsavedParts";

/**
 * `undoable`: a decision can still be taken back, and only here. `decisions`: those whose taking back is asked about,
 * where not all are for being undoable.
 */
export function useAlignmentLeave({
  undoable = () => false,
  decisions = () => [],
}: { undoable?: () => boolean; decisions?: () => AlignmentDecision[] }) {
  const { dirty: chosen, holds: holdsChoice, has: hasChoice } = useUnsavedParts();
  const { dirty: sending, holds: holdsSending } = useUnsavedParts();
  const { dirty: unsure, holds: holdsUnsure, has: hasUnsure } = useUnsavedParts();
  const asksSending = computed(() => sending.value || decisions().some(({ busy }) => busy));
  const asksUnsure = computed(() => unsure.value || decisions().some(({ problem }) => problem?.again));
  const { leaving, answer } = useLeaveGuard(() => chosen.value || asksSending.value || asksUnsure.value || undoable());
  /** As things stood when it was asked: a sending may end while the question is open. */
  const question = ref({ message: "", confirm: "" });
  watch(leaving, (asks) => {
    if (!asks) return;
    const parts = [
      ...(asksSending.value ? [t("alignments.leave.sending")] : []),
      ...(asksUnsure.value ? [t("alignments.leave.unknown")] : []),
      ...(chosen.value ? [t("alignments.leave.chosen")] : []),
      ...(undoable() ? [t("alignments.leave.decided")] : []),
    ];
    question.value = { message: parts.join(" "), confirm: chosen.value ? t("conceptReview.leave.confirm") : t("conceptReview.leave.anyway") };
  });

  /** Whether what is chosen in the row, or the way to find out about it, would go with it. */
  const keeps = (key: string) => hasChoice(key) || hasUnsure(key);

  return { chosen, sending, unsure, holdsChoice, holdsSending, holdsUnsure, keeps, leaving, question, answer };
}
