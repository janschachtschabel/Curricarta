import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type * as api from "@/api";
import { isolate } from "@/bidi";
import { messages, t } from "@/i18n/de";
import type { WorkChoice } from "@/settlingDraft";
import { doubtTexts, facetText, missingText, movedText, titleOf } from "@/settlingWords";

import { facetsOf, elsewhereOf, gapsOf, KNOWN_WORK, proposalOf, rowOf } from "./settlingFixtures";

const APP = join(process.cwd(), "..", "backend", "app");
const read = (...path: string[]) => readFileSync(join(APP, ...path), "utf8");
const quoted = (text: string) => [...text.matchAll(/"([^"]+)"/g)].map(([, value]) => value).sort();
const literal = (source: string, name: string) => quoted(new RegExp(`^${name} = Literal\\[([^\\]]*)\\]`, "m").exec(source)?.[1] ?? "");
const keys = (words: object) => Object.keys(words).sort();

type Same<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false;
const typesFollow: [
  Same<api.SettlingState, keyof typeof messages.settling.groups>,
  Same<api.SettlingMissing, keyof typeof messages.settling.missing>,
  Same<api.SettlingAtOdds, keyof typeof messages.settling.atOdds>,
  Same<api.SettlingUnsure | "similar_draft", keyof typeof messages.settling.unsure>,
  Same<api.FacetFact | "stages", keyof typeof messages.facets.facts>,
  Same<api.SchoolStage, keyof typeof messages.facets.stages>,
] = [true, true, true, true, true, true];

describe("the words of the editors' list", () => {
  const standing = read("domain", "standing.py");

  it("name each state, gap and doubt the backend sends, and no other", () => {
    const states = literal(standing, "Listed");
    expect(states).toHaveLength(6);
    for (const words of [messages.settling.groups, messages.settling.hints, messages.settling.numbers]) expect(keys(words)).toEqual(states);
    expect(keys(messages.settling.missing)).toEqual(literal(standing, "Missing"));
    expect(keys(messages.settling.unsure).filter((key) => key !== "similar_draft")).toEqual(literal(read("domain", "settling.py"), "Unsure"));
    expect(typesFollow.every(Boolean)).toBe(true);
  });

  it("name each subject, school form and stage a curriculum is counted by", () => {
    const subjects = [...read("domain", "subjects.py").matchAll(/^\s+Subject\("([^"]+)", "([^"]+)"/gm)].map(([, id, name]) => [id, name]);
    expect(subjects.length).toBeGreaterThan(40);
    expect(Object.entries(messages.facets.subjects).sort()).toEqual(subjects.sort());
    const forms = [...(/_NAMES[^=]*= \(([\s\S]*?)\n\)/.exec(read("domain", "school_forms.py"))?.[1] ?? "").matchAll(/^ {4}\("([^"]+)"/gm)];
    expect(keys(messages.facets.schoolForms)).toEqual(forms.map(([, id]) => id).sort());
    expect(keys(messages.facets.stages)).toEqual(literal(read("domain", "grades.py"), "Stage"));
  });

  it("tell a curriculum's subject, grades and school forms, or its stages where it has no grades", () => {
    expect(facetText(facetsOf())).toBe("Physik, Klassen 5 bis 10, Gymnasium");
    expect(facetText(facetsOf({ grades: { grade_from: 7, grade_to: 7 } }))).toBe("Physik, Klasse 7, Gymnasium");
    expect(facetText(facetsOf({ subject: null, grades: null, school_forms: [], stages: ["vocational"] }))).toBe("Berufliche Bildung");
    expect(facetText(facetsOf({ subject: "neu", grades: null, school_forms: [], stages: [] }))).toBe("neu");
    expect(facetText(facetsOf({ subject: null, grades: null, school_forms: [], stages: [] }))).toBe(t("settling.row.noFacets"));
  });

  it("tell the years before the first grade as the form does", () => {
    const grades = (grade_from: number, grade_to: number) => facetText(facetsOf({ subject: null, school_forms: [], grades: { grade_from, grade_to } }));
    expect(grades(0, 0)).toBe("Vor Klasse 1");
    expect(grades(0, 4)).toBe("Vor Klasse 1 bis Klasse 4");
  });

  it("tell an alike work there is from another curriculum of the list that may be of one", () => {
    const only = (changes: object) => doubtTexts(gapsOf("a", { proposal: proposalOf({ work: null, unsure: ["similar"], ...changes }) }));
    const same_work = [{ id: "b", title: "Plan B" }];
    expect(only({ similar_works: [KNOWN_WORK] })).toEqual([messages.settling.unsure.similar]);
    expect(only({ same_work })).toEqual([t("settling.unsure.similar_draft"), t("settling.doubts.maybeSame", { titles: isolate("Plan B") })]);
    expect(doubtTexts(gapsOf("a", { proposal: proposalOf({ same_work }) }))).toEqual([t("settling.doubts.sameWork", { titles: isolate("Plan B") })]);
  });

  it("tell what is missing, and what changed of a row", () => {
    expect(missingText(["work", "edition"])).toBe("Im Lehrplan fehlt noch: das Werk, die Ausgabe.");
    expect(movedText(["checked", "rights"])).toContain("die Prüfung, der Rechtestatus");
  });

  it("tell each doubt of a row", () => {
    expect(doubtTexts(rowOf("a"))).toEqual([]);
    expect(doubtTexts(rowOf("a", { disagrees: ["subject", "grades"] }))[0]).toContain("Fach, Klassen");
    expect(doubtTexts(gapsOf("a", { proposal: proposalOf({ unsure: ["variant", "similar"], similar_works: [KNOWN_WORK] }) }))).toEqual([messages.settling.unsure.variant, messages.settling.unsure.similar]);
    expect(doubtTexts(rowOf("a", { withdrawn_at: "2026-12-01T10:00:00Z", later_revision: 3 }))).toEqual([
      t("settling.doubts.withdrawn", { date: "01.12.2026" }),
      t("settling.doubts.later", { revision: 3 }),
    ]);
    expect(doubtTexts(rowOf("a", { check_failed: "lease_lost" }))[0]).toBe(`${t("settling.doubts.check_failed")} ${t("jobs.failures.lease_lost")}`);
  });

  it("ask no more why no work is proposed once the editor wrote a whole one", () => {
    const begun = { title: "Physik Gymnasium", short_title: "physik-gymnasium" };
    const of = gapsOf("a", { proposal: proposalOf({ work: null, unsure: ["region"], unfinished_work: begun }) });
    const whole = { kind: "new" as const, title: "Physik", region: "DE-HE", short_title: "physik" };
    const doubts = (work?: WorkChoice) => doubtTexts(of, work);

    expect(doubts()).toEqual([messages.settling.unsure.region]);
    // what is written so far names no work yet
    expect(doubts({ ...whole, region: "" })).toEqual([messages.settling.unsure.region]);
    expect(doubts({ ...whole, ...begun })).toEqual([messages.settling.unsure.region]);
    expect(doubts({ kind: "none" })).toEqual([messages.settling.unsure.region]);
    expect(doubts(whole)).toEqual([]);
    expect(doubts({ kind: "known", work: KNOWN_WORK })).toEqual([]);

    // one alike there is stays a question until a work there is is taken
    const alike = gapsOf("a", { proposal: proposalOf({ work: null, unsure: ["region", "similar"], similar_works: [KNOWN_WORK] }) });
    expect(doubtTexts(alike, whole)).toEqual([messages.settling.unsure.similar]);
    expect(doubtTexts(alike, { kind: "known", work: KNOWN_WORK })).toEqual([]);
  });

  it("tell a work of another country, what follows, and the work that would fit", () => {
    const [said, ...more] = doubtTexts(elsewhereOf("a"));
    expect(said).toContain("Der Lehrplan nennt Bayern, sein Werk Nordrhein-Westfalen.");
    expect(said).toContain("Nach dem Festschreiben steht Nordrhein-Westfalen für immer in der IRI.");
    expect(said).toContain(`Passen würde das Werk ${isolate("Physik Gymnasium 5-10 (Bayern, physik-gymnasium-5-10)")}`);
    expect(said).toContain("ändere vorher auf der Seite des Dokuments unter „Werk und Ausgabe“ das Werk oder die Länder.");
    expect(more).toEqual([]);
    // what keeps a work from being proposed is asked of a row that takes one here alone
    expect(doubtTexts(elsewhereOf("a", { proposal: proposalOf({ work: null, unsure: ["variant"] }) }))).toHaveLength(1);
  });

  it("tell which editions of its work would count beside it, and what to do", () => {
    const frozen = { id: "x", title: "Plan alt", edition: "2009", frozen: true };
    const draft = { id: "y", title: "Plan neu", edition: null, frozen: false };
    const said = (...other_editions: object[]) => doubtTexts(rowOf("a", { other_editions: other_editions as never }));

    expect(said()).toEqual([]);
    const [one] = said(frozen);
    expect(one).toContain(`Nach der Freigabe gelten zwei Ausgaben dieses Werks als aktuell: diese und ${isolate("Plan alt (2009)")}.`);
    expect(one).toContain("trag sie vorher auf seiner Seite unter „Werk und Ausgabe“ als „Ersetzte Ausgabe“ ein");
    expect(one).not.toContain("zuerst nur die ältere");
    // an older draft beside a newer one that is frozen
    expect(one).toContain("Ist dieser Lehrplan der ältere, dann schreib ihn zuerst fest.");
    const [other] = said(draft);
    expect(other).toContain(isolate("Plan neu"));
    expect(other).toContain("schreib zuerst nur die ältere fest");
    const [both] = said(frozen, draft);
    expect(both).toContain("mehrere Ausgaben");
    expect(both).toContain("trag sie vorher");
    expect(both).toContain("schreib zuerst nur die ältere fest");
    // not asked for, or an API of the image before
    expect(doubtTexts(rowOf("a", { other_editions: null }))).toEqual([]);
    expect(doubtTexts(rowOf("a", { other_editions: undefined as never }))).toEqual([]);
  });

  it("tell a check that was cancelled from one that failed", () => {
    expect(doubtTexts(rowOf("a", { check_failed: "cancelled" }))).toEqual([t("settling.doubts.check_cancelled")]);
  });

  it("name three of the others with the same work, and the number of the rest", () => {
    const others = (count: number) => Array.from({ length: count }, (_, at) => ({ id: `${at}`, title: at ? `Plan ${at}` : null }));
    const [three] = doubtTexts(gapsOf("a", { proposal: proposalOf({ same_work: others(3) }) }));
    expect(three).toContain("Plan 1");
    expect(three).toContain(t("settling.untitled"));
    expect(three).not.toContain("weiter");
    expect(doubtTexts(gapsOf("a", { proposal: proposalOf({ same_work: others(5) }) }))[0]).toContain("und 2 weitere Lehrpläne");
  });

  it("have a name for a curriculum without a title", () => {
    expect(titleOf({ title: null })).toBe(t("settling.untitled"));
    expect(titleOf({ title: "Physik" })).toBe("Physik");
  });
});
