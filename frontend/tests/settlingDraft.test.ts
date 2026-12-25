import { describe, expect, it } from "vitest";

import { draftOf, newWorkKey, openParts, workToSend } from "@/settlingDraft";
import { changedParts } from "@/settlingChanges";
import { choosable, doubtsOf } from "@/settlingChoice";

import { facetsOf, gapsOf, KNOWN_WORK, NEW_WORK, proposalOf, rowOf } from "./settlingFixtures";

const later = { looked_at: 40, all: 41 };

describe("what is to be sent for a row", () => {
  it("begins from what is proposed", () => {
    expect(draftOf(gapsOf("a"))).toEqual({ work: { kind: "new", title: NEW_WORK.title, region: "DE-NW", short_title: NEW_WORK.short_title }, issuer: "", edition: "2019" });
    expect(draftOf(gapsOf("a", { proposal: proposalOf({ work: KNOWN_WORK }) })).work).toEqual({ kind: "known", work: KNOWN_WORK });
  });

  it("begins with no work where none is sure, the country alone known", () => {
    expect(draftOf(gapsOf("a", { proposal: proposalOf({ work: null, unsure: ["subject"] }) })).work).toEqual({ kind: "none" });
  });

  // stored, but no letter or digit in it: the server says it is missing
  it("begins with what the document has where the server takes it for none", () => {
    expect(draftOf(gapsOf("a", { issuer: "–" })).issuer).toBe("–");
  });

  it("names what is still open, of what the row lacks alone", () => {
    const row = gapsOf("a");
    const draft = draftOf(row);

    expect(openParts(row, draft)).toEqual(["issuer"]);
    expect(openParts(row, { ...draft, issuer: "–" })).toEqual(["issuer"]);
    expect(openParts(row, { ...draft, issuer: "MSB" })).toEqual([]);
    expect(openParts(row, { ...draft, issuer: "MSB", work: { kind: "none" } })).toEqual(["work"]);
    expect(openParts(gapsOf("a", { missing: ["edition"], issuer: null }), { ...draft, work: { kind: "none" } })).toEqual([]);
  });

  it.each([
    ["title", " ", "work_title"],
    ["region", "", "region"],
    ["short_title", "Physik 5", "short_title"],
  ])("takes a new work for open whose %s the server refuses", (field, value, part) => {
    const row = gapsOf("a", { missing: ["work"] });
    const work = { kind: "new" as const, title: "Physik", region: "DE-NW", short_title: "physik", [field]: value };

    expect(openParts(row, { ...draftOf(row), work })).toEqual([part]);
  });

  // the name begun for a curriculum that says more than it: another curriculum has just that name, or would
  it("takes a name begun for the row for open until both its parts say more", () => {
    const begun = { title: "Religion Gymnasium 5-10", short_title: "religion-gymnasium-5-10" };
    const row = gapsOf("a", { missing: ["work"], proposal: proposalOf({ work: null, unsure: ["variant"], unfinished_work: begun }) });
    const open = (changes: object) => openParts(row, { ...draftOf(row), work: { kind: "new", region: "DE-NW", ...begun, ...changes } });

    expect(draftOf(row).work).toEqual({ kind: "none" });
    expect(open({})).toEqual(["work_name"]);
    expect(open({ title: " Religion Gymnasium 5-10 ", short_title: "religion-evangelisch" })).toEqual(["work_name"]);
    expect(open({ title: "Religion evangelisch" })).toEqual(["work_name"]);
    expect(open({ title: "Religion evangelisch", short_title: "religion-evangelisch" })).toEqual([]);
    // or until the editor says that the name is complete
    expect(open({ complete: true })).toEqual([]);
    expect(open({ complete: true, title: " " })).toEqual(["work_title"]);
  });

  it("does not send that the name was said to be complete", () => {
    const row = gapsOf("a", { missing: ["work"] });
    const work = { kind: "new" as const, title: "Physik", region: "DE-NW", short_title: "physik" };
    expect(workToSend(row, { ...draftOf(row), work: { ...work, complete: true } })).toEqual({ title: "Physik", region: "DE-NW", short_title: "physik" });
  });

  it("sends a known work by its id, a new one by its name, and none for a row that has one", () => {
    const row = gapsOf("a");
    expect(workToSend(row, draftOf(row))).toEqual({ title: NEW_WORK.title, region: "DE-NW", short_title: NEW_WORK.short_title });
    expect(workToSend(row, { ...draftOf(row), work: { kind: "known", work: KNOWN_WORK } })).toEqual({ work_id: "w9" });
    expect(workToSend(gapsOf("a", { missing: ["issuer"] }), draftOf(row))).toBeNull();
  });

  // its own work names nothing and cannot be completed: only another helps
  it("sends another work for a row whose own lacks its country or short title", () => {
    const row = gapsOf("a", { missing: ["short_title"], work: { id: "w1", title: "Physik", region: "DE-NW", short_title: null, iri: null } });
    expect(workToSend(row, draftOf(row))).toEqual({ title: NEW_WORK.title, region: "DE-NW", short_title: NEW_WORK.short_title });
  });

  it("knows two rows with the same new work by its country and short title", () => {
    const key = (title: string) => newWorkKey(gapsOf("a"), { ...draftOf(gapsOf("a")), work: { kind: "new", title, region: "DE-NW", short_title: "physik" } });

    expect(key("Physik")).toBe(key("Kernlehrplan Physik"));
    expect(newWorkKey(gapsOf("a"), { ...draftOf(gapsOf("a")), work: { kind: "known", work: KNOWN_WORK } })).toBeNull();
    expect(newWorkKey(gapsOf("a", { missing: ["issuer"] }), draftOf(gapsOf("a")))).toBeNull();
  });
});

describe("which rows may be chosen", () => {
  const filled = { ...draftOf(gapsOf("a")), issuer: "MSB" };

  it("are those with their gaps filled, those whose check is owed, and those ready", () => {
    expect(choosable(gapsOf("a"), filled, true)).toBe(true);
    expect(choosable(gapsOf("a"), draftOf(gapsOf("a")), true)).toBe(false);
    expect(choosable(rowOf("a", { state: "check_owed" }), filled, true)).toBe(true);
    expect(choosable(rowOf("a"), filled, true)).toBe(true);
  });

  it.each(["violations", "checking", "frozen"] as const)("are none in the state %s", (state) => {
    expect(choosable(rowOf("a", { state }), filled, true)).toBe(false);
  });

  it("are none ready where the service has no base for its IRIs, the first pass still open", () => {
    expect(choosable(rowOf("a"), filled, false)).toBe(false);
    expect(choosable(rowOf("a", { state: "check_owed" }), filled, false)).toBe(true);
  });

  it("are left to be chosen one by one where something is to be looked at", () => {
    expect(doubtsOf(rowOf("a"))).toEqual([]);
    expect(doubtsOf(rowOf("a", { disagrees: ["subject"] }))).toEqual(["disagrees"]);
    expect(doubtsOf(gapsOf("a", { proposal: proposalOf({ unsure: ["variant"] }) }))).toEqual(["unsure"]);
    expect(doubtsOf(gapsOf("a", { proposal: proposalOf({ same_work: [{ id: "b", title: "B" }] }) }))).toEqual(["same_work"]);
    expect(doubtsOf(rowOf("a", { withdrawn_at: "2026-12-01T10:00:00Z" }))).toEqual(["withdrawn"]);
    expect(doubtsOf(rowOf("a", { later_revision: 3 }))).toEqual(["later"]);
    expect(doubtsOf(rowOf("a", { state: "check_owed", check_failed: "internal" }))).toEqual(["check_failed"]);
  });
});

describe("what changed of a row since it was shown", () => {
  it("is nothing for the same row read again, nor for one read without its proposals", () => {
    expect(changedParts(gapsOf("a"), gapsOf("a"))).toEqual([]);
    expect(changedParts(gapsOf("a"), gapsOf("a", { proposal: null }), false)).toEqual([]);
  });

  it.each([
    ["state", { state: "violations" as const }],
    ["title", { title: "Anders" }],
    ["title", { regions: ["DE-HE"] }],
    ["title", { valid_from: "2020" }],
    ["checked", { checked_run: "x5-other" }],
    ["checked", { check_failed: "internal" }],
    ["work", { work: null }],
    ["issuer", { issuer: "Anders" }],
    ["edition", { edition: "1999" }],
    ["violations", { violations: 2 }],
    ["rights", { rights_status: "geschuetzt" as const }],
    ["facets", { facets: [facetsOf({ subject: "chemie" })] }],
    ["statements", { statements: later }],
    ["later", { later_revision: 4 }],
    ["withdrawn", { withdrawn_at: "2026-12-01T10:00:00Z" }],
    ["named", { named: true }],
    ["proposal", { proposal: proposalOf() }],
  ])("is told: %s", (part, changes) => {
    expect(changedParts(rowOf("a"), rowOf("a", changes))).toEqual([part]);
  });
});
