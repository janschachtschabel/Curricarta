// What an editor enters of an entry's rights (SourceRights.vue; backend app/api/source_register.py, _check_terms): how
// it differs from the entry, what of it is missing, and how it follows an entry that others changed meanwhile.
import { ApiError, type RightsStatus, type SourceChange, type SourceDetail } from "@/api";
import type { Fault } from "@/fieldFaults";
import { t } from "@/i18n/de";
import { plainText, signsOf } from "@/plainText";

export interface RightsDraft {
  rights_status: RightsStatus;
  rights_evidence: string;
  license: string;
}
export type RightsField = "rights_evidence" | "license";
export type Terms = Pick<SourceDetail, "rights_status" | "rights_evidence" | "license">;

/** The most signs the server takes. */
export const MOST = { rights_evidence: 2000, license: 200 } as const satisfies Record<RightsField, number>;
const FIELDS = Object.keys(MOST) as RightsField[];

export function draftOf(source: Terms): RightsDraft {
  return { rights_status: source.rights_status, rights_evidence: source.rights_evidence ?? "", license: source.license ?? "" };
}

export const needsEvidence = (draft: RightsDraft) => draft.rights_status !== "unklar";
export const needsLicense = (draft: RightsDraft) => draft.rights_status === "offen_lizenziert";

/** What differs from the entry, as the server keeps it; a new status brings its evidence even in the old one's words. */
export function changesOf(draft: RightsDraft, source: Terms): SourceChange {
  const isNew = draft.rights_status !== source.rights_status;
  const [evidence, license] = [plainText(draft.rights_evidence), plainText(draft.license)];
  return {
    ...(isNew ? { rights_status: draft.rights_status } : {}),
    ...((isNew && needsEvidence(draft)) || evidence !== plainText(source.rights_evidence ?? "") ? { rights_evidence: evidence || null } : {}),
    ...(license !== plainText(source.license ?? "") ? { license: license || null } : {}),
  };
}

/** What is missing, or too long once it is as the server keeps it. */
export function faultsOf(draft: RightsDraft): Fault<RightsField>[] {
  const missing: Fault<RightsField>[] = [];
  if (needsEvidence(draft) && !plainText(draft.rights_evidence)) missing.push(["rights_evidence", t("entryPage.rights.evidenceMissing")]);
  if (needsLicense(draft) && !plainText(draft.license)) missing.push(["license", t("entryPage.rights.licenseMissing")]);
  const long = FIELDS.filter((field) => signsOf(plainText(draft[field])) > MOST[field]);
  return [...missing, ...long.map((field) => [field, t("entryPage.rights.tooLong", { most: MOST[field] })] as const)];
}

/** The fields the server's refusal is about; none where it is about none of them. */
export function faultsIn(error: unknown): Fault<RightsField>[] {
  if (!(error instanceof ApiError)) return [];
  if (error.code === "evidence_missing") return [["rights_evidence", t("entryPage.rights.evidenceMissing")]];
  if (error.code === "license_missing") return [["license", t("entryPage.rights.licenseMissing")]];
  if (error.code !== "validation_failed" || !Array.isArray(error.details.errors)) return [];
  const named = (error.details.errors as { loc?: unknown }[]).flatMap(({ loc }) => (Array.isArray(loc) ? (loc as unknown[]) : []));
  return FIELDS.filter((field) => named.includes(field)).map((field) => [field, t("entryPage.rights.unfit")] as const);
}

export function sameTerms(a: Terms, b: Terms): boolean {
  return a.rights_status === b.rights_status && a.rights_evidence === b.rights_evidence && a.license === b.license;
}

/** Whether the entry stands as it was asked for. */
export function holds(now: Terms, sent: SourceChange): boolean {
  return Object.entries(sent).every(([name, value]) => now[name as keyof Terms] === value);
}

/** `draft` where it was changed since `before`, else the entry as it stands now. */
export function follow(draft: RightsDraft, before: RightsDraft, now: Terms): RightsDraft {
  const next = draftOf(now);
  return {
    rights_status: draft.rights_status === before.rights_status ? next.rights_status : draft.rights_status,
    rights_evidence: draft.rights_evidence === before.rights_evidence ? next.rights_evidence : draft.rights_evidence,
    license: draft.license === before.license ? next.license : draft.license,
  };
}
