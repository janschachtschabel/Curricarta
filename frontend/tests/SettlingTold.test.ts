import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { noteText } from "@/settlingWords";

import { documentOf } from "./documentFixtures";
import { gapsOf, KNOWN_WORK, proposalOf, rowOf } from "./settlingFixtures";
import { beginSettling, change, checkAxe, choose, endSettling, openSettling, press, rowBox, said, server, settle } from "./settlingPage";

// What the page says where a condition decides it: each sentence is true of what stands there.
type Page = Awaited<ReturnType<typeof openSettling>>;
const boxOf = (page: Page, title: string) => page.findAll("li.settling-row").find((one) => one.get("h4").text().startsWith(title))!;
const chosen = (page: Page, title: string) => rowBox(page, title).element.checked;
const results = (page: Page) => page.get("[data-test=results]").text();
const WORK = { ...KNOWN_WORK, id: "w9", iri: null };
const edition = (changes: object = {}) =>
  documentOf({ id: "z", title: "Physik, schon fertig", work: WORK, issuer: "MSB", edition: "2019", iri: "https://example.org/x", frozen_at: "2026-12-20T10:00:00Z", ...changes });
const taken = noteText({ kind: "taken", others: [{ title: "Physik, schon fertig" }] });

beforeEach(() => beginSettling([]));
afterEach(endSettling);

describe("an edition there is already", () => {
  it("is told of a row of the same work, issuer and edition, which choosing all leaves out in both passes", async () => {
    server.editions = [edition()];
    const lacking = { missing: ["work" as const], issuer: "msb", edition: "2019", proposal: proposalOf({ work: KNOWN_WORK }) };
    server.rows = [gapsOf("a", lacking), rowOf("b", { work: WORK, issuer: "MSB" }), rowOf("c", { work: WORK, issuer: "MSB", edition: "2012" })];
    const page = await openSettling();
    expect(boxOf(page, "Lehrplan a").text()).toContain(taken);
    expect(boxOf(page, "Lehrplan b").text()).toContain(taken);
    expect(boxOf(page, "Lehrplan c").text()).not.toContain(taken);
    expect(vi.mocked(api.listWorkDocuments).mock.calls).toEqual([["w9"]]);
    await press(page, "all-check");
    await press(page, "all-freeze");
    expect(["a", "b", "c"].map((id) => chosen(page, `Lehrplan ${id}`))).toEqual([false, false, true]);
    await checkAxe(page.html());
  });

  it("lets a row go that was chosen before it was known, and stays told after the refusal", async () => {
    server.rows = [rowOf("a", { work: WORK, issuer: "MSB" })];
    const page = await openSettling();
    await choose(page, "Lehrplan a");
    server.editions = [edition()];
    vi.mocked(api.freezeDocument).mockRejectedValue(new ApiError("server", 409, "iri_taken", "Taken.", { iri: "https://example.org/x" }));
    await press(page, "start-freeze");
    await press(page, "confirm");
    expect(boxOf(page, "Lehrplan a").text()).toContain(taken);

    await choose(page, "Lehrplan a"); // by its own box, having read it
    await press(page, "reload");
    expect(chosen(page, "Lehrplan a")).toBe(true);

    server.editions = [];
    await press(page, "reload");
    server.editions = [edition()];
    await press(page, "reload");
    expect(chosen(page, "Lehrplan a")).toBe(false);
  });

  it("found under an open question closes it: nothing goes, and it is said why", async () => {
    server.rows = [rowOf("a", { work: WORK, issuer: "MSB" }), rowOf("b")];
    let arrive = () => {};
    vi.mocked(api.listWorkDocuments).mockImplementation((work) => (work === "w9" ? new Promise((resolve) => (arrive = () => resolve([edition()]))) : Promise.resolve([])));
    const page = await openSettling();
    await press(page, "all-freeze");
    await press(page, "start-freeze");
    expect(page.get("[role=dialog]").text()).toContain(t("settling.freeze.title", { count: 2 }));
    arrive();
    await settle();
    expect(page.find("[role=dialog]").exists()).toBe(false);
    expect(said(page)).toContain(t("settling.questionTaken"));
    expect([chosen(page, "Lehrplan a"), chosen(page, "Lehrplan b")]).toEqual([false, true]);
    expect(api.freezeDocument).not.toHaveBeenCalled();
  });

  it("found of a chosen row says that, not that it changed", async () => {
    server.rows = [rowOf("a", { work: WORK, issuer: "MSB" })];
    let arrive = () => {};
    vi.mocked(api.listWorkDocuments).mockImplementation(() => new Promise((resolve) => (arrive = () => resolve([edition()]))));
    const page = await openSettling();
    await choose(page, "Lehrplan a");
    arrive();
    await settle();
    expect(said(page)).toBe(t("settling.takenSaid", { count: 1 }));
    expect(said(page)).not.toContain("geändert");
  });

  it("is no question of a draft copy, nor told where it cannot be read", async () => {
    server.editions = [edition()];
    server.rows = [rowOf("a", { work: WORK, issuer: "MSB", named: true })];
    const page = await openSettling();
    expect(page.text()).not.toContain(taken);
    vi.mocked(api.listWorkDocuments).mockRejectedValue(new ApiError("network", 0));
    server.rows = [rowOf("b", { work: WORK, issuer: "MSB" })];
    await press(page, "reload");
    expect(page.text()).not.toContain(taken);
    expect(page.find("[role=alert]").exists()).toBe(false);
  });

  it("is told once of one that stands in the list itself", async () => {
    server.editions = [edition({ id: "b", iri: null, title: "Lehrplan b" })];
    server.rows = [rowOf("a", { work: WORK, issuer: "MSB" }), rowOf("b", { work: WORK, issuer: "MSB" })];
    const page = await openSettling();
    expect(boxOf(page, "Lehrplan a").text()).toContain(noteText({ kind: "twin", others: [{ title: "Lehrplan b", at: { place: 2, state: "ready" } }] }));
  });

  it("is not looked for while a pass runs", async () => {
    server.rows = [gapsOf("a", { proposal: proposalOf({ issuer: "MSB" }) }), rowOf("b", { state: "check_owed" })];
    const page = await openSettling();
    await choose(page, "Lehrplan a", "Lehrplan b");
    vi.mocked(api.startDocumentCheck).mockImplementationOnce((id) => {
      change(id, { state: "check_owed", missing: [], proposal: null });
      return Promise.reject(new ApiError("server", 409, "job_open", "Open."));
    });
    vi.mocked(api.startDocumentCheck).mockReturnValueOnce(new Promise(() => {}));
    await press(page, "start-check");
    expect(page.text()).toContain(t("settling.row.working"));
    expect(api.listWorkDocuments).not.toHaveBeenCalledWith("made-a");
  });

  it("not frozen yet, and not shown in the list, is a twin", async () => {
    server.editions = [edition({ iri: null, frozen_at: null, title: "Physik, weiter unten" })];
    server.rows = [rowOf("a", { work: WORK, issuer: "MSB" })];
    const page = await openSettling();
    expect(page.text()).toContain(noteText({ kind: "twin", others: [{ title: "Physik, weiter unten" }] }));
  });
});

describe("the question before the second pass", () => {
  it("says for each rights status how many there are, and what others will see", async () => {
    server.rows = [rowOf("a"), rowOf("b"), rowOf("c", { rights_status: "unklar" })];
    const page = await openSettling();
    await press(page, "all-freeze");
    await press(page, "start-freeze");
    const text = page.get("[role=dialog]").text();
    expect(text).toContain("2 Lehrpläne: Beim Rechtestatus „amtliches Werk“ sehen andere Gliederung, Angaben und Wortlaut.");
    expect(text).toContain("1 Lehrplan: Beim Rechtestatus „ungeklärt“ sehen andere Gliederung und Angaben, nicht den Wortlaut.");
  });

  it("speaks of the one that is chosen alone, and of its revision", async () => {
    server.rows = [rowOf("a", { statements: { looked_at: 1, all: 9 }, revision: 2 })];
    const page = await openSettling();
    await choose(page, "Lehrplan a");
    await press(page, "start-freeze");
    const text = page.get("[role=dialog]").text();
    expect(text).toContain("Er enthält Aussagen, die noch niemand angesehen hat.");
    expect(text).not.toContain("davon");
    expect(text).toContain("Lehrplan a (Revision 2)");
  });
});

describe("choosing all", () => {
  it("counts every row that stays out by its reason, and shows how many of all are chosen", async () => {
    server.rows = [...Array.from({ length: 52 }, (_, at) => rowOf(`o${at}`, { state: "check_owed" })), gapsOf("g1"), gapsOf("g2", { missing: ["edition"], disagrees: ["subject"] })];
    const page = await openSettling();
    await press(page, "all-check");
    expect(said(page)).toBe([t("settling.choose.count", { count: 50 }), t("settling.choose.doubted", { count: 1 }), t("settling.choose.lacking", { count: 1 }), t("settling.choose.hidden", { count: 2 })].join(" "));
    expect(page.get("#settling-check-count").text()).toBe(t("settling.choose.ofAll", { count: 50, total: 54 }));
  });
});

describe("the list read anew", () => {
  it("is said to be so only where it was", async () => {
    server.rows = [rowOf("a")];
    const page = await openSettling();
    await press(page, "reload");
    expect(said(page)).toContain(t("settling.reloaded"));
    vi.mocked(api.listSettling).mockRejectedValue(new ApiError("server", 500));
    await press(page, "reload");
    expect(page.text()).toContain(t("settling.reloadFailed"));
    expect(said(page)).not.toContain(t("settling.reloaded"));
  });
});

describe("the result of a pass", () => {
  it("counts those that were frozen and not published", async () => {
    server.rows = [rowOf("a"), rowOf("b")];
    vi.mocked(api.publishDocument).mockRejectedValue(new ApiError("server", 409, "rights_changed", "Changed."));
    const page = await openSettling();
    await press(page, "all-freeze");
    await press(page, "start-freeze");
    await press(page, "confirm");
    expect(results(page)).toContain(t("settling.results.frozenOnly", { count: 2 }));
    expect(said(page)).toContain(t("settling.results.frozenOnly", { count: 2 }));
  });

  it("says what of a stopped row was saved", async () => {
    server.rows = [gapsOf("a", { proposal: proposalOf({ issuer: "MSB" }) })];
    vi.mocked(api.editDocument).mockRejectedValue(new ApiError("server", 409, "metadata_changed", "Changed.", { now: {} }));
    const page = await openSettling();
    await press(page, "all-check");
    await press(page, "start-check");
    expect(results(page)).toContain(t("settling.results.saved", { parts: "das Werk" }));
    change("a", {});
    await settle();
  });
});
