// A document's title, issuer, edition and countries and its work (plan M1 9.10, Paket 9d1 N5; backend app/api/document_meta.py):
// only the fields changed are sent, an emptied one as none; a work is one there is, looked up by its title
// (WorkForm.vue), or a new one, its short title checked before it is sent. A field's
// problem goes to its field; a document closed to the change (frozen, or its IRI holding the issuer and the edition)
// is to be read again; another refusal is said by its code.
import {
  ApiError,
  editDocument,
  setWork,
  type CurriculumDocument,
  type DocumentWork,
  type MetaFields,
  type NewWork,
  type SupersededEdition,
} from "@/api";
import { messages, t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";
import { word } from "@/registerWords";
import { problemText } from "@/rowRefusals";

/** The fields as the form holds them: a text each, and the countries. */
export interface MetaDraft {
  title: string;
  issuer: string;
  edition: string;
  regions: string[];
}

export const sameRegions = (one: readonly string[], other: readonly string[]): boolean =>
  one.length === other.length && one.every((region) => other.includes(region));

export type MetaOutcome = { outcome: "saved"; document: CurriculumDocument } | MetaRefusal;
/** The work is set: the document is to be read again. */
export type WorkOutcome = { outcome: "saved" } | MetaRefusal;
type MetaRefusal =
  | { outcome: "invalid"; field: string; problem: string }
  /** Closed to the change meanwhile, or changed by another: read the document again. */
  | { outcome: "closed"; code: string }
  | { outcome: "refused"; code: string }
  /** A work of its country and short title is there: this one, where the server names it. */
  | { outcome: "exists"; code: string; work: DocumentWork | null }
  | { outcome: "failed"; problem: Notice };

const CLOSING: ReadonlySet<string> = new Set(["frozen", "named", "metadata_changed", "work_changed"]);
const REFUSED: ReadonlySet<string> = new Set(["job_open", "not_extracted", "not_editor", "no_work"]);
const SHORT_TITLE = /^[a-z0-9]+(-[a-z0-9]+)*$/;

/**
 * The fields the draft changes, both sides trimmed - the server stores a text as sent, so a stored value may end on
 * a space -; one emptied as null. With an IRI the issuer and the edition stand as they are: never a change.
 */
export function metaChanges(document: CurriculumDocument, draft: MetaDraft): MetaFields {
  const changes: MetaFields = {};
  const keys = document.iri === null ? (["title", "issuer", "edition"] as const) : (["title"] as const);
  for (const key of keys) {
    const value = draft[key].trim() || null;
    if (value !== (document[key]?.trim() || null)) changes[key] = value;
  }
  // no IRI is made of them
  if (!sameRegions(draft.regions, document.regions)) changes.regions = draft.regions;
  return changes;
}

/** As the backend takes a work's short title, the last part of its IRI. */
export function shortTitleOk(text: string): boolean {
  return text.length <= 200 && SHORT_TITLE.test(text);
}

/** A new work begun from the document's own, and from its Land where the two do not fit; blank where it has none. */
export function newWorkFor({ work, at_odds, regions }: CurriculumDocument): NewWork {
  const elsewhere = at_odds?.length ? (regions.length === 1 ? regions[0] : "") : null;
  return { title: work?.title ?? "", region: elsewhere ?? work?.region ?? "", short_title: work?.short_title ?? "" };
}

/** Whether a new work would be this one over again; with another title the server puts it right where no other holds it. */
export const sameWork = (one: NewWork, work: DocumentWork | null): boolean =>
  work !== null && one.title.trim() === work.title && one.region === work.region && one.short_title === work.short_title;

/** A work in words: its title, then its land and short title where it has them. */
export function workWords(work: DocumentWork): string {
  const land = work.region ? word(messages.sources.countries, work.region) : "";
  const facts = [land, work.short_title].filter(Boolean).join(", ");
  return facts ? `${work.title} (${facts})` : work.title;
}

/** An edition superseded in words: as written, and its IRI. */
export function supersededWords({ edition, iri }: SupersededEdition): string {
  return t("documents.page.edition.supersedesOption", { edition: edition || t("documents.page.edition.none"), iri });
}

const landWords = (codes: readonly string[]): string => codes.map((code) => word(messages.sources.countries, code)).join(", ");

/**
 * What is said of a curriculum whose work is of another country than those it is for: its IRI takes the work's.
 * `way`: where it is put right, said from the editors' list, on the document's page, or there to its owner.
 */
export function elsewhereText(regions: readonly string[], work: Pick<DocumentWork, "region"> | null, way: keyof typeof messages.settling.atOddsWay): string {
  const said = t("settling.atOdds.work_region", { regions: landWords(regions), work: landWords(work?.region ? [work.region] : []) });
  return `${said} ${t(`settling.atOddsWay.${way}`)}`;
}

function refused(error: unknown, failed: string): MetaRefusal {
  const code = error instanceof ApiError ? error.code : undefined;
  if (code === "invalid_field") {
    const { field, problem } = (error as ApiError).details;
    if (typeof field === "string") return { outcome: "invalid", field, problem: problemText(problem) };
  }
  if (code === "work_exists") {
    const work = (error as ApiError).details.work as DocumentWork | undefined;
    return { outcome: "exists", code, work: work ? { ...work, iri: work.iri ?? null } : null };
  }
  if (code && CLOSING.has(code)) return { outcome: "closed", code };
  if (code && REFUSED.has(code)) return { outcome: "refused", code };
  return { outcome: "failed", problem: failureNotice(error, failed) };
}

const SHOWN = ["title", "issuer", "edition", "regions", "supersedes"] as const;
type Shown = Omit<CurriculumDocument, "supersedes"> & { supersedes: string | null };
const shownOf = (document: CurriculumDocument): Shown => ({ ...document, supersedes: document.supersedes?.id ?? null });

/** `shown`: the document the fields were changed from; one set by another since is not written over. */
export async function saveMeta(documentId: string, fields: MetaFields, shown?: CurriculumDocument): Promise<MetaOutcome> {
  const was = shown && shownOf(shown);
  const changed = was ? SHOWN.filter((key) => key in fields).map((key) => [key, was[key]]) : [];
  try {
    return { outcome: "saved", document: await (changed.length ? editDocument(documentId, fields, Object.fromEntries(changed)) : editDocument(documentId, fields)) };
  } catch (error) {
    return refused(error, t("documents.page.edition.saveFailed"));
  }
}

/** Whether the work a document has is the one sent. */
export function isSentWork(has: Partial<DocumentWork> | null | undefined, sent: NewWork | { work_id: string }): boolean {
  if (!has) return false;
  if ("work_id" in sent) return has.id === sent.work_id;
  return has.region === sent.region && has.short_title === sent.short_title && has.title?.trim() === sent.title.trim();
}

/** `shown`: the work the page shows at the document; with another there by now nothing is set. */
export async function saveWork(documentId: string, work: NewWork | { work_id: string }, shown: DocumentWork | null): Promise<WorkOutcome> {
  try {
    await setWork(documentId, work, shown?.id ?? null);
    return { outcome: "saved" };
  } catch (error) {
    // the one asked for, set by a request whose answer was lost
    if (error instanceof ApiError && error.code === "work_changed" && isSentWork(error.details.work as DocumentWork | null | undefined, work)) return { outcome: "saved" };
    return refused(error, t("documents.page.edition.workFailed"));
  }
}
