// A concept a person names by a label typed (plan M3d A5; rowInterpretation.ts): what stands in the way where the
// server did not link it, and what a refusal means there. The label may name a concept there is, one the editors
// rejected, or several; an answer lost says nothing about the link, and asked again the server answers with the same one.
import { ApiError, getConcept, type ConceptHit, type ConceptLink } from "@/api";
import { isolate } from "@/bidi";
import { codeOf, isLost } from "@/conceptRefusals";
import { t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";
import { problemText } from "@/rowRefusals";
import { MOST_FOUND } from "@/wordSearch";

const detailsOf = (error: unknown): Record<string, unknown> => (error instanceof ApiError ? error.details : {});

/**
 * Why what is called `name` was not linked, or that this is not known: it is named, as other words may stand in the
 * field by the time the answer comes, or another picker be open.
 */
export function linkFailure(error: unknown, name: string): Notice {
  if (!isLost(error)) return failureNotice(error, t("interpretation.concepts.linkFailed", { name: isolate(name) }));
  const answered = error instanceof ApiError && error.kind !== "network";
  return { text: t(`interpretation.concepts.linkUnknown.${answered ? "serverError" : "noAnswer"}`, { name: isolate(name) }), failed: true };
}

/** `linkFailure` of a label typed. */
export function labelFailure(error: unknown, label: string): Notice {
  const notice = linkFailure(error, label);
  if (codeOf(error) === "concept_decided") return { ...notice, explanation: t("interpretation.concepts.labelRejected") };
  if (codeOf(error) !== "invalid_field") return notice;
  const { problem } = detailsOf(error);
  return { ...notice, explanation: problem === "required" ? t("interpretation.concepts.noLabel") : problemText(problem) };
}

/** The concept a link is to was merged since it was read: the row read again names the one that stands for it. */
export const isMerged = (error: unknown) => codeOf(error) === "concept_decided" && detailsOf(error).state === "merged";

/**
 * The link of `links` a `stale_revision` names as it was read: not changed meanwhile, but to the concept the label
 * names, and decided on - a person takes it up again only as itself (backend app/db/interpretation_review.py).
 */
export function linkInTheWay(error: unknown, links: readonly ConceptLink[]): ConceptLink | undefined {
  const { stale } = detailsOf(error);
  if (codeOf(error) !== "stale_revision" || !Array.isArray(stale)) return undefined;
  const rows = stale as { id?: unknown; current?: unknown }[];
  return links.find(({ id, revision }) => rows.some((row) => row.id === id && row.current === revision));
}

/** The concepts a `label_taken` names, to choose from as the search's: it may not find them. One not read is left out. */
export async function namedConcepts(error: unknown): Promise<ConceptHit[]> {
  const { concepts } = detailsOf(error);
  const ids = Array.isArray(concepts) ? concepts.filter((id) => typeof id === "string").slice(0, MOST_FOUND) : [];
  const read = await Promise.all(ids.map((id) => getConcept(id).catch(() => null)));
  return read.flatMap((one) => {
    if (!one || (one.state !== "confirmed" && one.state !== "proposed")) return [];
    const { id, concept_class, label, qualifier, language } = one;
    return [{ id, concept_class, label, qualifier, language, broader: one.broader[0]?.label ?? null, confirmed: one.state === "confirmed" }];
  });
}
