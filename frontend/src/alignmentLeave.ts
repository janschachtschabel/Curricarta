// What a page with decisions on alignments asks before it is left (plan M3c D4, M3d A2; leaveGuard.ts): an entry or a
// relation chosen and not saved, a decision being sent, one not known to be saved, and one that can be taken back
// nowhere else. The rows tell of the first three (AlignmentItem.vue), each by its key.
import { ref, watch } from "vue";

import { t } from "@/i18n/de";
import { useLeaveGuard } from "@/leaveGuard";
import { useUnsavedParts } from "@/unsavedParts";

/** `undoable`: a decision can still be taken back, and only here. */
export function useAlignmentLeave(undoable: () => boolean = () => false) {
  const { dirty: chosen, holds: holdsChoice, has: hasChoice } = useUnsavedParts();
  const { dirty: sending, holds: holdsSending, has: hasSending } = useUnsavedParts();
  const { dirty: unsure, holds: holdsUnsure, has: hasUnsure } = useUnsavedParts();
  const { leaving, answer } = useLeaveGuard(() => chosen.value || sending.value || unsure.value || undoable());
  /** As things stood when it was asked: a sending may end while the question is open. */
  const question = ref({ message: "", confirm: "" });
  watch(leaving, (asks) => {
    if (!asks) return;
    const parts = [
      ...(sending.value ? [t("alignments.leave.sending")] : []),
      ...(unsure.value ? [t("alignments.leave.unknown")] : []),
      ...(chosen.value ? [t("alignments.leave.chosen")] : []),
      ...(undoable() ? [t("alignments.leave.decided")] : []),
    ];
    question.value = { message: parts.join(" "), confirm: chosen.value ? t("conceptReview.leave.confirm") : t("conceptReview.leave.anyway") };
  });

  /** Whether something would go with the row. */
  const holdsAny = (key: string) => hasChoice(key) || hasSending(key) || hasUnsure(key);

  return { chosen, sending, unsure, holdsChoice, holdsSending, holdsUnsure, holdsAny, leaving, question, answer };
}
