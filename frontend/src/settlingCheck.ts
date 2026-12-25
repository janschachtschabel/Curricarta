// The first pass for one row (plan M4 A2): the work, the issuer and the edition it lacks are sent as the draft has
// them, each with what was shown in its place, and then its check is started. The check goes on by itself.
import { editDocument, setWork, startDocumentCheck, type DocumentWork, type MetaFields, type NewWork, type SettlingRow } from "@/api";
import { t } from "@/i18n/de";
import { lacks, workToSend, type SettlingDraft } from "@/settlingDraft";
import { forSure, rowNow, Stopped, type RowEnd } from "@/settlingSteps";

/** `workId`: the work the row has now, for another row of the same new work. */
export type CheckEnd = RowEnd & { workId?: string };

type Work = NewWork | { work_id: string };

/** Whether the work a document has is the one sent. */
function isSent(has: Partial<DocumentWork> | null | undefined, sent: Work): boolean {
  if (!has) return false;
  if ("work_id" in sent) return has.id === sent.work_id;
  return has.region === sent.region && has.short_title === sent.short_title && has.title?.trim() === sent.title.trim();
}

async function sendWork({ id, work: shown }: SettlingRow, sent: Work): Promise<string | undefined> {
  const before = shown?.id ?? null;
  return forSure(
    async () => (await setWork(id, sent, before)).work?.id,
    async () => {
      const now = await rowNow(id);
      if (now && isSent(now.work, sent)) return { made: now.work?.id };
      return now && (now.work?.id ?? null) === before ? "not" : "changed";
    },
    t("settling.pass.workFailed"),
    ({ code, details }) => {
      const has = code === "work_changed" ? (details.work as DocumentWork | null | undefined) : null;
      return has && isSent(has, sent) ? has.id : null;
    },
  );
}

type Named = Pick<MetaFields, "issuer" | "edition">;
const NAMED = ["issuer", "edition"] as const;

async function sendNamed(row: SettlingRow, sent: Named): Promise<void> {
  const before = { issuer: row.issuer, edition: row.edition };
  const wanted = { ...before, ...sent };
  const same = (one: Partial<Named>, other: Named) => NAMED.every((part) => (one[part] ?? null) === other[part]);
  await forSure<true>(
    async () => {
      await editDocument(row.id, sent, before);
      return true;
    },
    async () => {
      const now = await rowNow(row.id);
      if (now && same(now, wanted)) return { made: true };
      return now && same(now, before) ? "not" : "changed";
    },
    t("settling.pass.namedFailed"),
    ({ code, details }) => (code === "metadata_changed" && same(details.now ?? {}, wanted) ? true : null),
  );
}

async function startCheck(row: SettlingRow): Promise<void> {
  await forSure<true>(
    async () => {
      await startDocumentCheck(row.id);
      return true;
    },
    async () => {
      const now = await rowNow(row.id);
      // running, or done since: who started it makes no difference
      if (now && (now.state === "checking" || now.checked_run !== row.checked_run)) return { made: true };
      return now?.state === "check_owed" ? "not" : "changed";
    },
    t("settling.pass.checkFailed"),
  );
}

export async function fillAndCheck(row: SettlingRow, draft: SettlingDraft, sameWork?: string): Promise<CheckEnd> {
  let workId: string | undefined;
  try {
    const work = workToSend(row, draft);
    if (work) workId = await sendWork(row, sameWork ? { work_id: sameWork } : work);
    const named: Named = {};
    for (const part of NAMED) if (lacks(row, part)) named[part] = draft[part].trim();
    if (Object.keys(named).length) await sendNamed(row, named);
    await startCheck(row);
    return { end: "done", workId };
  } catch (error) {
    if (error instanceof Stopped) return { ...error.why, workId };
    throw error;
  }
}
