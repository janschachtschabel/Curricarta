// A draft in a form of the document page's editor sections, where the document closes under it (plan M3a L; as
// ValueSection.vue keeps its own): on the form's own save (`refuse`), or as the section's reading finds it so. The
// draft stays, in words, to copy (ClosedDraft.vue) as long as there is one, and is a form again once a reading finds
// the document open. A reading is the later word: it takes the place of a refusal heard before it.
import { computed, ref, watch } from "vue";

/** What a section read, as far as it says whether the caller may edit it now. */
export interface EditableReading {
  editable: boolean;
  closed: string | null;
}

export function useClosedDraft(read: () => EditableReading, dirty: () => boolean) {
  const refused = ref<string | null>(null);
  watch(read, () => {
    refused.value = null;
  });

  const shut = computed(() => refused.value ?? (read().editable ? null : (read().closed ?? "forbidden")));
  /** The code the draft is kept under; none where the form stands - or no draft is there to keep. */
  const keptUnder = computed(() => (shut.value && dirty() ? shut.value : null));

  return { keptUnder, refuse: (code: string) => (refused.value = code) };
}
