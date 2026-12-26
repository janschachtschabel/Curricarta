// What the page of holdings shows (HoldingsView.vue; plan M4 A4), what that asks of the server, and how the page's
// address holds it (?bereich=vocational&stufe=primary&schulform=gymnasium): the whole table, or with a country and,
// of school, a subject what lies behind that cell (&fach=physik&land=DE-BY&aeltere=1).
import type { LocationQuery, LocationQueryRaw } from "vue-router";

import type { CellFilters, CoverageFilters, Sector } from "@/api";
import { SECTORS } from "@/curriculumFilters";
import { messages } from "@/i18n/de";
import { single } from "@/registerFilters";

/** The filter's value, and the cells' line, for what is not known. */
export const UNKNOWN = "none";
/** The stages of a school; the others are the sectors'. */
export const SCHOOL_STAGES = ["primary", "lower_secondary", "upper_secondary"] as const;
/** Those told under the line of another (backend app/domain/subjects.py, `group`): no cell is theirs. */
export const FINER_SUBJECTS: readonly string[] = ["ethik", "philosophie", "politik", "wirtschaft", "wirtschaftslehre"];
/** The lines of the table: what a subject is asked by. */
export const SUBJECT_LINES = Object.keys(messages.facets.subjects).filter((subject) => !FINER_SUBJECTS.includes(subject));
const FORMS = Object.keys(messages.facets.schoolForms);
/** As the register's countries are coded: one beside the German Länder may stand there too. */
const COUNTRY = /^[A-Z]{2}(-[A-Z0-9]{1,3})?$/;

export interface HoldingsFilters {
  sector: Sector;
  /** Empty for every one. */
  stage: string;
  schoolForm: string;
}

/** A cell of the table; the subject null but of school. */
export interface Place {
  subject: string | null;
  region: string;
}

const offered = (value: string, values: readonly string[]) => (value === UNKNOWN || values.includes(value) ? value : "");

export function filtersFromQuery(query: LocationQuery): HoldingsFilters {
  const sector = SECTORS.find((one) => one === query.bereich) ?? "school";
  const school = sector === "school";
  return {
    sector,
    stage: school ? offered(single(query.stufe), SCHOOL_STAGES) : "",
    schoolForm: school ? offered(single(query.schulform), FORMS) : "",
  };
}

/** The cell the address leads to; none where it names no whole one. */
export function placeFromQuery(query: LocationQuery): Place | null {
  const region = single(query.land);
  if (!COUNTRY.test(region)) return null;
  if (filtersFromQuery(query).sector !== "school") return { subject: null, region };
  const subject = offered(single(query.fach), SUBJECT_LINES);
  return subject ? { subject, region } : null;
}

export function queryOf({ sector, stage, schoolForm }: HoldingsFilters, place: Place | null = null, older = false): LocationQueryRaw {
  return {
    ...(sector !== "school" && { bereich: sector }),
    ...(stage && { stufe: stage }),
    ...(schoolForm && { schulform: schoolForm }),
    ...(place?.subject && { fach: place.subject }),
    ...(place && { land: place.region }),
    ...(place && older && { aeltere: "1" }),
  };
}

export function askedOf({ sector, stage, schoolForm }: HoldingsFilters): CoverageFilters {
  return { sector, ...(stage && { stage }), ...(schoolForm && { school_form: schoolForm }) };
}

export function askedOfCell(filters: HoldingsFilters, { subject, region }: Place): CellFilters {
  return { ...askedOf(filters), ...(subject && { subject }), region };
}
