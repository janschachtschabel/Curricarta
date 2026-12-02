// A draft in a form of the document page's editor sections, where the document closes under it (plan M3a L; as
// ValueSection.vue keeps its own): on the form's own save (`refuse`), or as the section's reading finds it so. The
// draft stays, in words, to copy (ClosedDraft.vue) as long as there is one, and is a form again once a reading finds
// the document open. A reading is the later word: it takes the place of a refusal heard before it. Closed, what the
// form said and asked goes with it - but that another changed a field of the draft -; open again, it says that the
// draft is not saved yet, and the keyboard, where it was at the draft kept, goes to its button.
import { computed, nextTick, ref, watch, type Ref } from "vue";

import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import type { Notice } from "@/notice";

/** What a section read, as far as it says whether the caller may edit it now. */
export interface EditableReading {
  editable: boolean;
  closed: string | null;
}

/** The form's parts: the draft kept (ClosedDraft.vue), what it says, its button, and what it may be asking. */
interface FormParts {
  notice: Ref<{ holdsFocus: () => boolean } | null>;
  failure: Ref<Notice | null>;
  status: Ref<string>;
  submit: Ref<HTMLElement | null>;
  questions?: Ref<boolean>[];
  /** The words for a field another changed too: they stand until the next save. */
  changedMeanwhile?: string;
}

/**
 * What a section says as a reading finds its document closed under a draft, to a screen reader (`readOnly`, its words):
 * the form went, and the keyboard with it. Once for the section; nothing where a draft's own alert says it.
 */
export function useClosingSaid(readOnly: () => string | null, drafted: () => boolean, heading: Ref<HTMLElement | null>): Ref<string> {
  const said = ref("");
  watch(readOnly, async (now) => {
    said.value = "";
    if (now === null || !drafted()) return;
    await nextTick(); // the drafts as they are kept
    const alert = heading.value?.closest("section")?.querySelector(".closed-draft [role=alert], .value-section__closed [role=alert]");
    if (!alert && readOnly() === now) said.value = now;
  });
  return said;
}

export function useClosedDraft(read: () => EditableReading, dirty: () => boolean, parts: FormParts) {
  const refused = ref<string | null>(null);
  /** The draft is kept since the form's own save was refused: its alert to say, a reading's the section's. */
  const ownRefusal = ref(false);
  watch(read, () => {
    refused.value = null;
  });

  const shut = computed(() => refused.value ?? (read().editable ? null : (read().closed ?? "forbidden")));
  /** The code the draft is kept under; none where the form stands - or no draft is there to keep. */
  const keptUnder = computed(() => (shut.value && dirty() ? shut.value : null));

  // at once, before what the same reading changes of the draft's row is said (the form's own watch)
  watch(
    keptUnder,
    (now, was) => {
      if (!now || was) return;
      const changed = parts.changedMeanwhile;
      if (!changed || !parts.failure.value?.text.startsWith(changed)) parts.failure.value = null;
      parts.status.value = "";
      for (const question of parts.questions ?? []) question.value = false;
    },
    { flush: "sync" },
  );
  watch(keptUnder, async (now, was) => {
    if (now || !was) return;
    ownRefusal.value = false;
    const held = parts.notice.value?.holdsFocus(); // before the render takes it
    await nextTick();
    if (shut.value) return;
    if (dirty()) parts.status.value = sayAnew(parts.status.value, t("documents.page.reopened"));
    if (held) parts.submit.value?.focus();
  });

  function refuse(code: string): void {
    ownRefusal.value = true;
    refused.value = code;
  }

  return { keptUnder, ownRefusal, refuse };
}
