import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { isolate } from "@/bidi";
import { t } from "@/i18n/de";
import { noteText } from "@/settlingWords";

import { gapsOf, KNOWN_WORK, proposalOf, rowOf } from "./settlingFixtures";
import { beginSettling, change, checkAxe, choose, endSettling, openSettling, press, rowBox, server } from "./settlingPage";

// What the page still holds of a row from before, once the row is another: over two readings, or two passes.
const CHEMISTRY = { id: null, title: "Chemie Gymnasium 5-10", region: "DE-NW", short_title: "chemie-gymnasium-5-10" };
type Page = Awaited<ReturnType<typeof openSettling>>;
const boxOf = (page: Page, title: string) => page.findAll("li.settling-row").find((one) => one.get("h4").text().startsWith(title))!;
async function type(page: Page, title: string, field: string, words: string): Promise<void> {
  const row = boxOf(page, title);
  if (!row.find("[data-test=row-form]").exists()) await page.get(`[aria-label="${t("settling.row.editOf", { title: isolate(title) })}"]`).trigger("click");
  const label = row.findAll("label").find((one) => one.text() === t("forms.required", { label: field }))!;
  await row.get(`[id="${label.attributes("for")}"]`).setValue(words);
}
const chosen = (page: Page, title: string) => rowBox(page, title).element.checked;
const sentWorks = () => vi.mocked(api.setWork).mock.calls.map(([id, work]) => [id, "work_id" in work ? work.work_id : work.short_title]);
const frozenIds = () => vi.mocked(api.freezeDocument).mock.calls.map(([id]) => id);

beforeEach(() => beginSettling([]));
afterEach(endSettling);

describe("what an editor wrote", () => {
  it("is all that is kept: another proposal since is the one sent", async () => {
    server.rows = [gapsOf("a")];
    const page = await openSettling();
    await type(page, "Lehrplan a", t("settling.row.issuer"), "MSB");
    change("a", { proposal: proposalOf({ work: CHEMISTRY, edition: "2021" }) });
    await press(page, "reload");
    expect(boxOf(page, "Lehrplan a").text()).toContain("Chemie Gymnasium 5-10");

    await press(page, "all-check");
    await press(page, "start-check");
    expect(sentWorks()).toEqual([["a", "chemie-gymnasium-5-10"]]);
    expect(vi.mocked(api.editDocument).mock.calls[0][1]).toEqual({ issuer: "MSB", edition: "2021" });
  });

  it("does not make a second work where the first pass made it for another row", async () => {
    server.rows = [gapsOf("a"), gapsOf("b", { proposal: proposalOf({ edition: "2020" }) })];
    const page = await openSettling();
    await type(page, "Lehrplan a", t("settling.row.issuer"), "MSB");
    await type(page, "Lehrplan b", t("settling.row.issuer"), "MSB");
    await choose(page, "Lehrplan a");
    change("b", { proposal: proposalOf({ work: KNOWN_WORK, edition: "2020" }) });
    await press(page, "start-check");
    await choose(page, "Lehrplan b");
    await press(page, "start-check");
    expect(sentWorks()).toEqual([["a", "physik-gymnasium-5-10"], ["b", "w9"]]);
  });

  it("of the work is a doubt once another is proposed, until it is written anew or the row chosen by itself", async () => {
    server.rows = [gapsOf("a", { missing: ["work"], issuer: "MSB", edition: "2019" })];
    const page = await openSettling();
    await type(page, "Lehrplan a", t("documents.page.edition.workTitle"), "Physik neu");
    await press(page, "all-check");
    expect(chosen(page, "Lehrplan a")).toBe(true);

    change("a", { proposal: proposalOf({ work: CHEMISTRY }) });
    await press(page, "reload");
    expect(chosen(page, "Lehrplan a")).toBe(false);
    expect(boxOf(page, "Lehrplan a").text()).toContain(noteText({ kind: "overtaken" }));
    await type(page, "Lehrplan a", t("documents.page.edition.workShortTitle"), "physik-neu");
    expect(boxOf(page, "Lehrplan a").text()).not.toContain(noteText({ kind: "overtaken" }));
    await checkAxe(page.html());
  });
});

describe("a row that was let go", () => {
  it("offers the work there is of its name, where the server refused a second one", async () => {
    server.rows = [gapsOf("a", { missing: ["work"], issuer: "MSB", edition: "2019" })];
    vi.mocked(api.setWork).mockRejectedValueOnce(new ApiError("server", 409, "work_exists", "Exists.", { work: KNOWN_WORK }));
    const page = await openSettling();
    await press(page, "all-check");
    await press(page, "start-check");
    expect(boxOf(page, "Lehrplan a").text()).toContain(noteText({ kind: "exists", work: KNOWN_WORK }));
    await press(page, "all-check");
    expect(chosen(page, "Lehrplan a")).toBe(false);

    await page.get(`[aria-label="${t("settling.row.editOf", { title: isolate("Lehrplan a") })}"]`).trigger("click");
    const first = boxOf(page, "Lehrplan a").findAll<HTMLInputElement>("input[type=radio]")[0];
    expect(first.element.checked).toBe(false);
    await first.setValue();
    await choose(page, "Lehrplan a");
    await press(page, "start-check");
    expect(sentWorks()).toEqual([["a", "physik-gymnasium-5-10"], ["a", KNOWN_WORK.id]]);
  });

  it("is not taken back by choosing all, but by its own box", async () => {
    server.rows = [rowOf("a"), rowOf("b")];
    const page = await openSettling();
    await choose(page, "Lehrplan a");
    change("a", { checked_run: "x5-other" });
    await press(page, "reload");
    await press(page, "all-freeze");
    expect([chosen(page, "Lehrplan a"), chosen(page, "Lehrplan b")]).toEqual([false, true]);
    expect(boxOf(page, "Lehrplan a").text()).toContain("die Prüfung");

    await choose(page, "Lehrplan a");
    expect(chosen(page, "Lehrplan a")).toBe(true);
    expect(boxOf(page, "Lehrplan a").text()).not.toContain("die Prüfung.");
  });

  it("by a pass says so and what changed, and is not sent again with the new check", async () => {
    server.rows = [rowOf("a"), rowOf("b")];
    vi.mocked(api.freezeDocument).mockImplementationOnce((id) => {
      change(id, { checked_run: "x5-other" });
      return Promise.reject(new ApiError("server", 409, "changed_since", "Changed.", { checked_run: "x5-other" }));
    });
    const page = await openSettling();
    await choose(page, "Lehrplan a");
    await press(page, "start-freeze");
    await press(page, "confirm");
    const text = boxOf(page, "Lehrplan a").text();
    expect(text).toContain(noteText({ kind: "stopped" }));
    expect(text).toContain("die Prüfung");

    await press(page, "all-freeze");
    await press(page, "start-freeze");
    await press(page, "confirm");
    expect(frozenIds()).toEqual(["a", "b"]);
    await choose(page, "Lehrplan a");
    expect(boxOf(page, "Lehrplan a").text()).not.toContain(noteText({ kind: "stopped" }));
  });
});

describe("a row read after its turn", () => {
  const readById = () => vi.mocked(api.listSettling).mock.calls.map(([asked]) => asked).filter((asked) => asked?.documents?.length);

  it("is asked for without a proposal where it went through", async () => {
    server.rows = [rowOf("a")];
    const page = await openSettling();
    await choose(page, "Lehrplan a");
    vi.mocked(api.listSettling).mockClear();
    await press(page, "start-freeze");
    await press(page, "confirm");

    expect(readById()[0]).toEqual({ documents: ["a"], proposals: false });
  });

  it("is asked for with it where it stopped, to say what changed", async () => {
    server.rows = [rowOf("a")];
    vi.mocked(api.freezeDocument).mockRejectedValueOnce(new ApiError("server", 409, "changed_since", "Changed.", {}));
    const page = await openSettling();
    await choose(page, "Lehrplan a");
    vi.mocked(api.listSettling).mockClear();
    await press(page, "start-freeze");
    await press(page, "confirm");

    expect(readById()[0]).toEqual({ documents: ["a"], proposals: true });
  });
});

describe("the same document twice", () => {
  const MADE = { id: "w1", title: "Physik", region: "DE-NW", short_title: "physik-gymnasium-5-10", iri: null };

  it("set aside stays so in the next pass, though its work is there by then", async () => {
    server.rows = [gapsOf("a", { missing: ["work"], issuer: "MSB", edition: "2019" }), gapsOf("b", { missing: ["work"], issuer: "MSB", edition: "2019" })];
    const page = await openSettling();
    await choose(page, "Lehrplan a", "Lehrplan b");
    await press(page, "start-check");
    await page.findAll("[role=dialog] input[type=radio]")[0].setValue();
    change("b", { proposal: proposalOf({ work: { ...MADE } }) });
    await press(page, "confirm");
    server.rows = server.rows.filter((row) => row.id === "b"); // the first is through, and off the list
    await press(page, "reload");

    expect(boxOf(page, "Lehrplan b").text()).toContain(noteText({ kind: "aside", title: "Lehrplan a" }));
    await press(page, "all-check");
    expect(chosen(page, "Lehrplan b")).toBe(false);
  });

  it("is a doubt of both rows, and asked about before anything is frozen", async () => {
    server.rows = [rowOf("a", { work: MADE, issuer: "MSB" }), rowOf("b", { work: MADE, issuer: "msb " }), rowOf("c")];
    const page = await openSettling();
    expect(boxOf(page, "Lehrplan a").text()).toContain(noteText({ kind: "twin", others: [{ title: "Lehrplan b", at: { place: 2, state: "ready" } }] }));
    await press(page, "all-freeze");
    expect(["a", "b", "c"].map((id) => chosen(page, `Lehrplan ${id}`))).toEqual([false, false, true]);

    await choose(page, "Lehrplan a", "Lehrplan b");
    await press(page, "start-freeze");
    expect(page.get("[role=dialog]").text()).toContain(t("settling.twice.title"));
    await page.findAll("[role=dialog] input[type=radio]")[0].setValue();
    await press(page, "confirm");
    expect(page.get("[role=dialog]").text()).toContain(t("settling.freeze.title", { count: 2 }));
    expect(api.freezeDocument).not.toHaveBeenCalled();
    await press(page, "confirm");
    expect(frozenIds()).toEqual(["a", "c"]);
  });

  // a copy of a frozen edition carries its IRI: work, issuer and edition are the same by right
  it("is not said of a row that has its IRI", async () => {
    server.rows = [rowOf("a", { work: MADE, named: true, later_revision: null }), rowOf("f", { work: MADE, state: "frozen", named: true })];
    const page = await openSettling();
    await press(page, "all-freeze");
    expect(chosen(page, "Lehrplan a")).toBe(true);
  });

  it("is no question of two draft copies", async () => {
    server.rows = [rowOf("a", { work: MADE, named: true }), rowOf("b", { work: MADE, named: true })];
    const page = await openSettling();
    await press(page, "all-freeze");
    await press(page, "start-freeze");
    expect(page.get("[role=dialog]").text()).toContain(t("settling.freeze.title", { count: 2 }));
  });

  it("says of several editions that all will count as current, and how one takes the other's place", async () => {
    server.rows = [rowOf("a", { work: MADE }), rowOf("b", { work: MADE, edition: "2009" })];
    const page = await openSettling();
    await choose(page, "Lehrplan a", "Lehrplan b");
    await press(page, "start-freeze");
    const all = page.findAll<HTMLInputElement>("[role=dialog] input[type=radio]").at(-1)!;
    const told = document.getElementById(all.attributes("aria-describedby")!)!.textContent;
    expect(told).toContain("gelten sie alle als aktuell.");
    expect(told).toContain("schreib zuerst nur die ältere fest");
    expect(told).toContain("„Ersetzte Ausgabe“");
    await checkAxe(page.html());
  });

  it("lets a third row of another edition go on whatever is said of the two", async () => {
    server.rows = [rowOf("a", { work: MADE }), rowOf("b", { work: MADE }), rowOf("c", { work: MADE, edition: "2012" })];
    const page = await openSettling();
    await choose(page, "Lehrplan a", "Lehrplan b", "Lehrplan c");
    await press(page, "start-freeze");
    const dialog = page.get("[role=dialog]");
    expect(dialog.findAll("input[type=radio]")).toHaveLength(2);
    // of one edition only one can be frozen: there are no two that count as current
    expect(dialog.text()).not.toContain("gelten sie alle als aktuell");
    expect(dialog.text()).toContain(t("settling.twice.others", { titles: isolate("Lehrplan c") }));
    await checkAxe(page.html());
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    await dialog.findAll("input[type=radio]")[1].setValue();
    await press(page, "confirm");
    await press(page, "confirm");
    expect(frozenIds()).toEqual(["b", "c"]);
  });
});
