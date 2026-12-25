// What the page of curricula shows (CurriculumFilter.vue; plan M4v A5), what that asks of the server, and how the
// page's address holds it (?suche=Physik&land=DE-TH&bereich=school&freigabe=nein), as the register's does (registerFilters.ts).
import type { LocationQuery, LocationQueryRaw } from "vue-router";

import type { DocumentFilters, Sector } from "@/api";
import { messages } from "@/i18n/de";
import { COUNTRIES, searchOf } from "@/registerFilters";
import { isEditor } from "@/session";

export interface CurriculumFilters {
  /** In the title, the issuer or the title of the work; blank for no search. */
  q: string;
  /** Empty for every Land; "DE" for what is marked for all of them. */
  region: string;
  sector: Sector | "";
  /** Whether published, for the editors, who see all; empty for either. */
  published: Published | "";
}

/** As the address says it, and what it asks. */
const PUBLISHED = { ja: true, nein: false } as const;
export type Published = keyof typeof PUBLISHED;

export const publishedOf = (value: unknown): Published | "" => (value === "ja" || value === "nein" ? value : "");

export const SECTORS = Object.keys(messages.documents.sectors) as Sector[];

/** The filter the address holds; what it holds that the filter does not know, or does not offer the account, is left out. */
export function filtersFromQuery(query: LocationQuery): CurriculumFilters {
  return {
    q: searchOf(query.suche),
    region: COUNTRIES.find((value) => value === query.land) ?? "",
    sector: SECTORS.find((value) => value === query.bereich) ?? "",
    published: isEditor() ? publishedOf(query.freigabe) : "",
  };
}

/** The filter as the address holds it: only what it sets. */
export function queryOf({ q, region, sector, published }: CurriculumFilters): LocationQueryRaw {
  return {
    ...(q && { suche: q }),
    ...(region && { land: region }),
    ...(sector && { bereich: sector }),
    ...(published && { freigabe: published }),
  };
}

/** What the filter asks of the server: only what it sets. */
export function askedOf({ q, region, sector, published }: CurriculumFilters): DocumentFilters {
  return { ...(q && { q }), ...(region && { region }), ...(sector && { sector }), ...(published && { published: PUBLISHED[published] }) };
}
