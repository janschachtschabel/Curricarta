// What the editors send for a row of their list, "Freigabe in Reihe" (plan M4 A2; SettlingForm.vue): the work, the
// issuer and the edition it lacks, begun from what is proposed. It stands in the row before anything is sent. A row that
// carries its IRI lacks none of them; what a row has is changed on its document's page.
import type { NewWork, SettlingMissing, SettlingRow, SettlingWork } from "@/api";
import { shortTitleOk } from "@/documentMeta";
import { slugs } from "@/documentRevision";

export type WorkChoice =
  | { kind: "none" }
  | { kind: "known"; work: SettlingWork }
  /** `complete`: the editor says that the name the server only began is the whole one. Never sent. */
  | ({ kind: "new"; complete?: boolean } & NewWork);

export interface SettlingDraft {
  work: WorkChoice;
  issuer: string;
  edition: string;
}

/** What the editor wrote of it; the rest is as proposed. */
export type SettlingWritten = Partial<SettlingDraft>;

const OF_THE_WORK: ReadonlySet<SettlingMissing> = new Set(["work", "region", "short_title"]);

export function lacksWork({ named, missing }: SettlingRow): boolean {
  return !named && missing.some((part) => OF_THE_WORK.has(part));
}

export function lacks({ named, missing }: SettlingRow, part: "issuer" | "edition"): boolean {
  return !named && missing.includes(part);
}

export function newWorkOf(work: SettlingWork): WorkChoice {
  return { kind: "new", title: work.title, region: work.region ?? "", short_title: work.short_title ?? "" };
}

/** What is proposed; an issuer or an edition the server takes for none stands as the document has it. */
export function draftOf(row: SettlingRow): SettlingDraft {
  const work = (lacksWork(row) && row.proposal?.work) || null;
  return {
    work: work === null ? { kind: "none" } : work.id === null ? newWorkOf(work) : { kind: "known", work },
    issuer: row.proposal?.issuer ?? row.issuer ?? "",
    edition: row.proposal?.edition ?? row.edition ?? "",
  };
}

/** Whether a new work's title or short title is still the name the server only began: it tells the row from no other. */
export function isUnfinished({ proposal }: SettlingRow, field: "title" | "short_title", value: string): boolean {
  return proposal?.unfinished_work?.[field] === value.trim();
}

/** Whether the server's beginning is still there for the editor to finish, or to call complete. */
export function hasBeginning(row: SettlingRow, work: NewWork): boolean {
  return isUnfinished(row, "title", work.title) || isUnfinished(row, "short_title", work.short_title);
}

/** `work_name`: what tells it from another, where the server only began it. */
export type OpenPart = "work" | "work_title" | "region" | "short_title" | "work_name" | "issuer" | "edition";

/** What of a work its row leaves open. */
export function openOfWork(row: SettlingRow, work: WorkChoice): OpenPart[] {
  if (work.kind === "none" || (work.kind === "known" && work.work.id === null)) return ["work"];
  if (work.kind === "known") return [];
  const open: OpenPart[] = [];
  if (!work.title.trim()) open.push("work_title");
  if (!work.region) open.push("region");
  if (!shortTitleOk(work.short_title)) open.push("short_title");
  return !open.length && !work.complete && hasBeginning(row, work) ? ["work_name"] : open;
}

/** What of the row's gaps the draft leaves open. */
export function openParts(row: SettlingRow, draft: SettlingDraft): OpenPart[] {
  const open = lacksWork(row) ? openOfWork(row, draft.work) : [];
  return [...open, ...(["issuer", "edition"] as const).filter((part) => lacks(row, part) && !slugs(draft[part]))];
}

/** The work to send; null where the row has one that names it. */
export function workToSend(row: SettlingRow, { work }: SettlingDraft): NewWork | { work_id: string } | null {
  if (!lacksWork(row) || work.kind === "none") return null;
  if (work.kind === "known") return work.work.id === null ? null : { work_id: work.work.id };
  return { title: work.title.trim(), region: work.region, short_title: work.short_title };
}

/** The new work the row gets, as two rows of one are told: by its country and short title, what its IRI is made of. */
export function newWorkKey(row: SettlingRow, draft: SettlingDraft): string | null {
  const work = workToSend(row, draft);
  return work && "short_title" in work ? `${work.region}/${work.short_title}` : null;
}
