// The alignments of concepts to authority data in the page's words (plan M3c D4): where an entry is read, who an
// alignment is from, and a run by its kind.
import type { Alignment, AlignmentSystem } from "@/api";
import { t } from "@/i18n/de";
import { byPerson, madeWords } from "@/interpretationWords";
import { CV, statusOf } from "@/reviewStatus";

/** The concept is the entry: one of a system at most. */
export const EXACT = `${CV}rel_exactMatch`;
/** What an entry chosen by hand is to its concept, unless the editor says otherwise. */
export const CLOSE = `${CV}rel_closeMatch`;

/** Where each system shows its entries: no other place is linked to. */
const HOSTS: Record<AlignmentSystem, string> = { wikidata: "www.wikidata.org", gnd: "d-nb.info", esco: "data.europa.eu" };
/** What stands before an entry's id there; one of ESCO is named by its IRI. */
const PATHS: Partial<Record<AlignmentSystem, string>> = { wikidata: "/entity/", gnd: "/gnd/" };

/** The IRI of an entry found by a search. */
export function entryIri(system: AlignmentSystem, id: string): string {
  const path = PATHS[system];
  return path ? `https://${HOSTS[system]}${path}${encodeURIComponent(id)}` : id;
}

/** The id a person tells an entry by, out of its IRI; none of one that is named by its address alone. */
export function entryId(system: AlignmentSystem, iri: string): string | null {
  const [address, path] = [entryAddress(system, iri), PATHS[system]];
  const before = `https://${HOSTS[system]}${path}`;
  return path && address?.startsWith(before) ? decodeURIComponent(address.slice(before.length)) || null : null;
}

/** Where the entry is read, by https; none for what is no address of its system. */
export function entryAddress(system: AlignmentSystem, iri: string): string | null {
  let url: URL;
  try {
    url = new URL(iri);
  } catch {
    return null;
  }
  // the IRIs of Wikidata and ESCO say http, both answer by https
  if (url.protocol === "http:") url.protocol = "https:";
  const own = url.protocol === "https:" && url.host === HOSTS[system] && !url.username && !url.password;
  return own ? url.href : null;
}

/** Who it is from and how far it is reviewed: never by a colour or a sign alone. */
export function alignmentMade(alignment: Alignment): string {
  const proposed = !byPerson(alignment) && statusOf(alignment.review_status) === "proposed";
  return proposed ? t("alignments.item.machine") : madeWords(alignment);
}

/** A run by its job's kind. */
export function runWord(kind: string): string {
  return t(`alignments.run.kinds.${kind === "align.choose" ? "model" : "rule"}`);
}
