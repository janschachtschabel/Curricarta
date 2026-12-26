// The table of holdings in words (plan M4 A4): a cell always says what lies here, never that there is no such
// curriculum - an empty one is told to be empty here, and what the register knows beside.
import type { Coverage, CoverageCell, CoverageLine } from "@/api";
import { UNKNOWN, type HoldingsFilters, type Place } from "@/holdingsFilters";
import { LOCALE, messages, t } from "@/i18n/de";
import { COUNTRIES } from "@/registerFilters";
import { word } from "@/registerWords";

export const countryName = (region: string): string => word(messages.sources.countries, region);

export const subjectName = (subject: string): string =>
  subject === UNKNOWN ? t("holdings.withoutSubject") : word(messages.holdings.subjects, subject);

/** What a cell is of, as its page is called. */
export function placeName({ subject, region }: Place, { sector }: HoldingsFilters): string {
  const line = subject === null ? word(messages.documents.sectors, sector) : subjectName(subject);
  return t("holdings.place", { line, country: countryName(region) });
}

/** The cell of `region`; one the server does not name holds nothing. */
export function cellAt(line: CoverageLine | undefined, region: string): CoverageCell {
  return line?.cells.find((cell) => cell.region === region) ?? { region, here: 0, older: 0, register: "none" };
}

export const lineAt = (coverage: Coverage, subject: string | null): CoverageLine | undefined =>
  coverage.lines.find((line) => line.subject === subject);

export function cellText({ here, older, register }: CoverageCell): string {
  if (here) return t(older ? "holdings.cell.withOlder" : "holdings.cell.plans", { count: here });
  if (older) return t("holdings.cell.onlyOlder", { count: older });
  return t(register === "known" ? "holdings.cell.known" : "holdings.cell.nothing");
}

/** Whether there is something to be shown behind the cell. */
export const leadsOn = ({ here, older, register }: CoverageCell): boolean => here + older > 0 || register === "known";

/** The countries of the table: the Länder and Germany, whether anything lies there or not, and any other named. */
export function countriesOf({ lines }: Coverage): string[] {
  const named = lines.flatMap(({ cells }) => cells.map(({ region }) => region));
  const others = [...new Set(named)].filter((region) => !(COUNTRIES as readonly string[]).includes(region));
  return [...COUNTRIES, ...others.sort()];
}

/** The lines by their subject's name, those without a subject last. */
export function linesOf({ lines }: Coverage): CoverageLine[] {
  const last = (line: CoverageLine) => Number(line.subject === UNKNOWN);
  const name = (line: CoverageLine) => subjectName(line.subject ?? "");
  return [...lines].sort((a, b) => last(a) - last(b) || name(a).localeCompare(name(b), LOCALE));
}
