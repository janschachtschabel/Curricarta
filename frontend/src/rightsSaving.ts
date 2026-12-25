// Saving an entry's rights (SourceRights.vue; plan M4v A7). The page may have stood open for long: before anything is
// sent the entry and its documents are read again, and where its terms or how many are published are others than were
// shown, nothing is sent, how it stands is shown, and it is the editor's to press anew. A status that opens the wording
// is asked about once more, by what was just read. The status shown goes along: changed in the moment between, the
// server refuses (`rights_changed`), and it is the same. An answer lost, the entry is read again (answerLost.ts).
import { computed, onMounted, ref, type Ref } from "vue";

import { ApiError, getSource, listDocuments, updateSource, type SourceDetail } from "@/api";
import { answerLost } from "@/answerLost";
import type { Fault } from "@/fieldFaults";
import { messages, t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { isBrought, opensWording } from "@/publicationWords";
import { word } from "@/registerWords";
import { changesOf, faultsIn, faultsOf, follow, holds, sameTerms, type RightsDraft, type RightsField } from "@/rightsDraft";
import { useStrayPress } from "@/strayPress";

interface RightsForm {
  source: () => SourceDetail;
  draft: Ref<RightsDraft>;
  /** What the form's region holds. */
  status: Ref<string>;
  faultsAt: (found: readonly Fault<RightsField>[]) => Promise<void>;
  clear: () => void;
  /** The entry as it stands now, for the page. */
  changed: (now: SourceDetail) => void;
}

export function useRightsSaving({ source, draft, status, faultsAt, clear, changed }: RightsForm) {
  const busy = ref(false);
  const failure = ref<Notice | null>(null);
  /** What the question is about, while it is asked. */
  const asked = ref<RightsDraft | null>(null);
  const { replaced, stray } = useStrayPress();

  /** How many curricula of the entry are published; null: not read. An editor is told every document. */
  const published = ref<number | null>(null);
  const reading = ref(true);
  async function count(): Promise<number | null> {
    try {
      return (await listDocuments(source().id)).filter((one) => one.published_at).length;
    } catch {
      return null; // said; the form stands
    }
  }
  onMounted(async () => {
    published.value = await count();
    reading.value = false;
  });

  const concerned = computed(() => {
    if (published.value === null) return t("entryPage.rights.publishedUnknown");
    if (!published.value) return t("entryPage.rights.publishedNone");
    return t("entryPage.rights.publishedSome", { count: published.value });
  });
  const question = computed(() => {
    // a file an account brought in is open by a published curriculum alone (backend app/db/access.py)
    const later = isBrought(source()) && published.value === 0;
    return later ? [concerned.value, t("entryPage.rights.opensLater")].join(" ") : [t("entryPage.rights.opens"), concerned.value].join(" ");
  });

  /** The entry is others' by now: shown as it stands, what was typed kept, and `why` nothing more is done. */
  function stands(now: SourceDetail, why: string): void {
    changed(now);
    failure.value = {
      text: [
        why,
        t("entryPage.rights.nowStands", { rights: word(messages.sources.rights, now.rights_status) }),
        concerned.value,
        t("entryPage.rights.checkAgain"),
      ].join(" "),
      failed: true,
    };
  }

  function saved(now: SourceDetail, sent: RightsDraft): void {
    // what was typed since it was sent stays
    draft.value = follow(draft.value, sent, now);
    status.value = sayAnew(status.value, t("entryPage.rights.saved"));
    changed(now);
  }

  /** Whether all is as it was shown; else said. */
  async function unchanged(): Promise<boolean> {
    const [now, many] = await Promise.all([getSource(source().id), count()]);
    const before = published.value;
    published.value = many;
    reading.value = false;
    if (sameTerms(now, source()) && (many === before || many === null || before === null)) return true;
    stands(now, t("entryPage.rights.changedMeanwhile"));
    return false;
  }

  /** The answer did not come: how the entry stands by now. */
  async function lost(sent: RightsDraft, before: SourceDetail, error: unknown): Promise<void> {
    try {
      const now = await getSource(before.id);
      if (holds(now, changesOf(sent, before))) saved(now, sent);
      else if (sameTerms(now, before)) failure.value = failureNotice(error, t("entryPage.rights.saveFailed"));
      else stands(now, t("entryPage.rights.lostMeanwhile"));
    } catch {
      // no word of trying again beside it: it may be saved
      failure.value = { text: t("entryPage.rights.saveUnknown"), failed: true };
    }
  }

  async function send(sent: RightsDraft): Promise<void> {
    const before = source();
    try {
      saved(await updateSource(before.id, { ...changesOf(sent, before), rights_status_seen: before.rights_status }), sent);
    } catch (error) {
      const faulty = faultsIn(error);
      if (faulty.length) await faultsAt(faulty);
      else if (answerLost(error)) await lost(sent, before, error);
      else if (error instanceof ApiError && error.code === "rights_changed") {
        // nothing to be shown as it stands where it cannot be read either
        const now = await getSource(before.id).catch(() => null);
        published.value = await count();
        // the browser repeats a request whose answer was lost: what the repeat met may be the editor's own saving
        if (now && holds(now, changesOf(sent, before))) saved(now, sent);
        else if (now) stands(now, t("entryPage.rights.changedMeanwhile"));
        else failure.value = failureNotice(error, t("entryPage.rights.saveFailed"));
      } else failure.value = failureNotice(error, t("entryPage.rights.saveFailed"));
    }
  }

  async function submit(): Promise<void> {
    if (busy.value) return; // the button stays focusable while busy, so it can be pressed again
    failure.value = null;
    status.value = "";
    clear();
    const wanted = { ...draft.value };
    const nothing = !Object.keys(changesOf(wanted, source())).length;
    const faulty = nothing ? [] : faultsOf(wanted);
    if (faulty.length) return faultsAt(faulty);
    busy.value = true;
    try {
      if (await unchanged()) {
        if (nothing) {
          const rights = word(messages.sources.rights, source().rights_status);
          status.value = sayAnew(status.value, t("entryPage.rights.unchanged", { rights }));
        } else if (opensWording(wanted.rights_status) && !opensWording(source().rights_status)) {
          replaced();
          asked.value = wanted;
        } else await send(wanted);
      }
    } catch (error) {
      failure.value = failureNotice(error, t("entryPage.rights.saveFailed"));
    }
    busy.value = false;
  }

  /** The answer to the question; none for a moment, the dialog having come over the button pressed. */
  async function answer(yes: boolean): Promise<void> {
    const wanted = asked.value;
    if (!wanted || stray()) return;
    asked.value = null;
    if (!yes) return;
    busy.value = true;
    failure.value = null;
    try {
      // the question may have stood for long
      if (await unchanged()) await send(wanted);
    } catch (error) {
      failure.value = failureNotice(error, t("entryPage.rights.saveFailed"));
    }
    busy.value = false;
  }

  return { busy, failure, asking: computed(() => asked.value !== null), reading, concerned, question, submit, answer };
}
