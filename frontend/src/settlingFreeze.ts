// The second pass for one row (plan M4 A2): frozen, with the check it was shown with, and what this froze published to
// every account under the rights it was shown with. A freeze cannot be taken back: where the answer is lost, only a
// row found frozen with that same check is this one's; one another froze is left to be published by itself.
import { ApiError, freezeDocument, getDocument, listWorkDocuments, publishDocument, type SettlingRow } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";
import { forSure, rowNow, Stopped, type RowEnd } from "@/settlingSteps";

/** The edition whose IRI the row would have: its document, where it is found. */
export interface TakenIri {
  iri: string;
  id: string | null;
  title: string | null;
  /** None of its own work's editions has it: another work has the same country and short title. */
  otherWork: boolean;
}

/** `frozen`: whether the row was frozen, however it ended. */
export type FreezeEnd = RowEnd & { frozen: boolean; taken?: TakenIri };

async function takenBy(error: unknown, row: SettlingRow): Promise<TakenIri | undefined> {
  if (!(error instanceof ApiError) || error.code !== "iri_taken" || typeof error.details.iri !== "string") return undefined;
  const { iri } = error.details as { iri: string };
  // it says more where it can: not finding the edition is no failure of the row's
  const editions = row.work ? await listWorkDocuments(row.work.id).catch(() => null) : null;
  const has = editions?.find((one) => one.iri === iri);
  return { iri, id: has?.id ?? null, title: has?.title ?? null, otherWork: editions !== null && !has };
}

/** Another froze it meanwhile: said so, and whether every account has it by now, not as a refusal of this one. */
async function byAnother({ error }: Stopped, id: string): Promise<FreezeEnd | null> {
  if (!(error instanceof ApiError) || error.code !== "frozen") return null;
  const published = await getDocument(id).then(({ published_at }) => published_at !== null, () => false);
  return { end: "stopped", frozen: false, notice: { text: t(published ? "settling.pass.otherPublished" : "settling.pass.otherFrozen"), failed: true } };
}

async function freeze({ id }: SettlingRow, checkedRun: string): Promise<void> {
  await forSure<true>(
    async () => {
      await freezeDocument(id, false, checkedRun);
      return true;
    },
    async () => {
      const now = await rowNow(id);
      if (now?.checked_run !== checkedRun) return "changed";
      if (now.state === "frozen") return { made: true };
      return now.state === "ready" ? "not" : "changed";
    },
    t("settling.pass.freezeFailed"),
  );
}

async function publish({ id, rights_status }: SettlingRow): Promise<void> {
  await forSure<true>(
    async () => {
      await publishDocument(id, rights_status);
      return true;
    },
    async () => ((await getDocument(id)).published_at ? { made: true } : "not"),
    t("settling.pass.publishFailed"),
  );
}

/** A row that is frozen: published to every account. */
export async function publishRow(row: SettlingRow): Promise<FreezeEnd> {
  try {
    await publish(row);
    return { end: "done", frozen: true };
  } catch (error) {
    if (error instanceof Stopped) return { ...error.why, frozen: true };
    throw error;
  }
}

export async function freezeAndPublish(row: SettlingRow): Promise<FreezeEnd> {
  if (row.checked_run === null) {
    const explanation = refusalText("check_owed") ?? undefined;
    return { end: "stopped", frozen: false, notice: { text: t("settling.pass.freezeFailed"), explanation, failed: true } };
  }
  try {
    await freeze(row, row.checked_run);
  } catch (error) {
    if (!(error instanceof Stopped)) throw error;
    const other = await byAnother(error, row.id);
    if (other) return other;
    const taken = await takenBy(error.error, row);
    return { ...error.why, frozen: false, ...(taken && { taken }) };
  }
  return publishRow(row);
}
