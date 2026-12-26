import { readFileSync } from "node:fs";
import { join } from "node:path";

import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type Coverage, type CurriculumDocument, type KnownPlan } from "@/api";
import { FINER_SUBJECTS } from "@/holdingsFilters";
import { t } from "@/i18n/de";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";
import HoldingsView from "@/views/HoldingsView.vue";

import { violations } from "./axe";
import { cellOf, coverageOf, knownPlan, lineOf } from "./coverageFixtures";
import { documentOf } from "./documentFixtures";
import { deferred } from "./registerEntries";
import { observeResizes, scrollsSideways } from "./resizeObservers";

let shown: VueWrapper | null = null;

const STOCK = coverageOf(
  [
    lineOf("physik", [
      cellOf("DE-BY", { here: 3 }),
      cellOf("DE-NW", { here: 2, older: 1 }),
      cellOf("DE-HE", { older: 1 }),
      cellOf("DE-SN", { register: "known" }),
    ], { here: 4 }),
    lineOf("none", [cellOf("DE-BY", { here: 1 })]),
  ],
  { total: 5, without_subject: 1 },
);

const page = (entries: CurriculumDocument[], total = entries.length) => ({ entries, total, limit: 50, offset: 0 });
const known = (entries: KnownPlan[], total = entries.length) => ({ entries, total, limit: 50, offset: 0 });
const plan = (id: string) =>
  documentOf({ id, title: `Plan ${id}`, own: false, may_edit: false, published_at: "2026-11-04T10:00:00Z", frozen_at: "2026-11-03T10:00:00Z" });

function serve(coverage: Coverage = STOCK) {
  return {
    coverage: vi.spyOn(api, "getCoverage").mockImplementation(() => Promise.resolve(structuredClone(coverage))),
    list: vi.spyOn(api, "pageDocuments").mockResolvedValue(page([plan("d1"), plan("d2")])),
    register: vi.spyOn(api, "listKnownPlans").mockResolvedValue(known([knownPlan("a")])),
  };
}

async function open(query: Record<string, string> = {}): Promise<VueWrapper> {
  await router.push({ name: "holdings", query });
  shown = mount(HoldingsView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

/** The cell of a row in the table, by the words of its line and column. */
function cell(wrapper: VueWrapper, line: string, country: string) {
  const column = wrapper.findAll("thead th").findIndex((one) => one.text() === country);
  const row = wrapper.findAll("tbody tr").find((one) => one.get("th").text() === line);
  return row!.findAll("th, td")[column];
}

beforeEach(() => {
  vi.restoreAllMocks();
  api.setToken("curricarta_token");
  setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  clearSession();
  api.clearToken();
  document.body.innerHTML = "";
});

describe("the page of holdings", () => {
  it("opens with the schools and says what an empty cell means", async () => {
    const { coverage } = serve();
    const wrapper = await open();

    expect(coverage).toHaveBeenCalledWith({ sector: "school" });
    const lead = wrapper.get("[data-test=holdings-lead]").text();
    expect(lead).toMatch(/^Im Bildungsbereich „Schulbildung“ liegen hier 5 Lehrpläne \(Stand \d\d:\d\d\)\./);
    // no cell is empty: it is told by its words
    expect(lead).toContain("„Hier nichts“ heißt nur: Hier liegt keiner, nicht: Es gibt keinen.");
    expect(lead).toContain("Eigene Entwürfe und frühere Revisionen findest du unter „Lehrpläne“.");
    // one of two countries counts once in its row
    expect(cell(wrapper, "Physik", t("holdings.columns.total")).text()).toBe("4");
    expect(wrapper.text()).toContain("Bei 1 Lehrplan fehlt das Fach ganz oder zum Teil.");
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("an_empty_cell_never_says_there_is_none", async () => {
    serve();
    const wrapper = await open();

    expect(cell(wrapper, "Physik", "Bayern").text()).toBe("3 Lehrpläne");
    expect(cell(wrapper, "Physik", "Nordrhein-Westfalen").text()).toBe("2 Lehrpläne, ältere Ausgabe vorhanden");
    expect(cell(wrapper, "Physik", "Hessen").text()).toBe("hier nur eine ältere Ausgabe");
    expect(cell(wrapper, "Physik", "Sachsen").text()).toBe("hier nichts · im Register bekannt");
    expect(cell(wrapper, "Physik", "Berlin").text()).toBe("hier nichts");
    expect(cell(wrapper, "Ohne Fach", "Bayern").text()).toBe("1 Lehrplan");
    const cells = wrapper.findAll("tbody td").map((one) => one.text());
    // a cell is told in words, none left blank, and none denies that there is one
    expect(cells.filter((words) => !words || /^0|gibt|kein/.test(words))).toEqual([]);
    // the subjects without a row are spoken of
    expect(wrapper.text()).toContain("Fächer, zu denen hier nichts liegt und das Register nichts kennt, stehen nicht in der Tabelle.");
  });

  it("a_cell_leads_to_its_list", async () => {
    const { list, register } = serve();
    const wrapper = await open({ stufe: "lower_secondary" });

    const link = cell(wrapper, "Physik", "Nordrhein-Westfalen").get("a");
    // out of the table the link still says of what
    expect(link.attributes("aria-label")).toBe("Physik, Nordrhein-Westfalen: 2 Lehrpläne, ältere Ausgabe vorhanden");
    await link.trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.query).toEqual({ stufe: "lower_secondary", fach: "physik", land: "DE-NW" });
    expect(list).toHaveBeenCalledWith({ mapped: true, sector: "school", stage: "lower_secondary", subject: "physik", region: "DE-NW" }, { limit: 50 });
    // the register knows of none there: nothing is asked of it, and it is not spoken of
    expect(register).not.toHaveBeenCalled();
    const heading = wrapper.get("h2");
    expect(heading.text()).toBe("Physik, Nordrhein-Westfalen");
    expect(document.activeElement).toBe(heading.element);
    expect(document.title).toContain("Physik, Nordrhein-Westfalen");
    expect(wrapper.findAll("tbody tr")).toHaveLength(2);
    expect(await violations(wrapper.html())).toEqual([]);

    // the older editions only when asked for
    await wrapper.get("[data-test=older]").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-test=older]").attributes("aria-pressed")).toBe("true");
    expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ mapped: true, superseded: true }), { limit: 50 });

    // the way back keeps the filter, and the keyboard finds the cell again
    await wrapper.get("[data-test=back]").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ stufe: "lower_secondary" });
    expect(document.activeElement).toBe(cell(wrapper, "Physik", "Nordrhein-Westfalen").get("a").element);
  });

  it("names what the register knows behind a cell, as addresses and not as curricula", async () => {
    const { list, register } = serve();
    list.mockResolvedValue(page([]));
    const wrapper = await open({ fach: "physik", land: "DE-SN" });

    expect(register).toHaveBeenCalledWith({ sector: "school", subject: "physik", region: "DE-SN" }, { limit: 50 });
    expect(wrapper.text()).toContain("Hier liegt nichts.");
    expect(wrapper.text()).toContain("Eine Adresse im Register ist noch kein Lehrplan hier");
    const entry = wrapper.get("[data-test=known] a");
    expect([entry.text(), entry.attributes("href")]).toEqual(["Rahmenplan a", "/quellen/a"]);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("lists the other sectors by country, without a table of subjects", async () => {
    const { list } = serve(
      coverageOf([lineOf(null, [cellOf("DE-SN", { here: 2 }), cellOf("DE-TH", { register: "known" })])], { sector: "vocational", without_subject: null }),
    );
    const wrapper = await open({ bereich: "vocational" });

    expect(wrapper.find("table").exists()).toBe(false);
    const countries = wrapper.findAll("[data-test=countries] > li").map((one) => one.text());
    expect(countries).toHaveLength(17);
    expect(countries).toContain("Sachsen: 2 Lehrpläne");
    expect(countries).toContain("Thüringen: hier nichts · im Register bekannt");
    expect(countries).toContain("Bayern: hier nichts");
    // stages and school forms are asked of schools
    expect(wrapper.find("#holdings-stage").exists()).toBe(false);

    await wrapper.get("[data-test=countries] a").trigger("click");
    await flushPromises();
    expect(list).toHaveBeenCalledWith({ mapped: true, sector: "vocational", region: "DE-SN" }, { limit: 50 });
    expect(wrapper.get("h2").text()).toBe("Berufsbildung, Sachsen");
  });

  it("filters by stage and school form in the address, and says whom that leaves out", async () => {
    const { coverage } = serve({ ...STOCK, without_stage: 2, without_school_form: 1 });
    const wrapper = await open();
    await wrapper.get("#holdings-stage").setValue("upper_secondary");
    await flushPromises();
    await wrapper.get("#holdings-form").setValue("gymnasium");
    await flushPromises();

    expect(coverage).toHaveBeenLastCalledWith({ sector: "school", stage: "upper_secondary", school_form: "gymnasium" });
    expect(router.currentRoute.value.query).toEqual({ stufe: "upper_secondary", schulform: "gymnasium" });
    expect(wrapper.get("[data-test=holdings-lead]").text()).toMatch(/^Zu deiner Auswahl im Bildungsbereich „Schulbildung“ liegen hier 5 Lehrpläne/);
    expect(wrapper.text()).toContain("Bei 2 Lehrplänen ist die Stufe nicht bekannt. Sie fehlen in dieser Auswahl.");
    expect(wrapper.text()).toContain("Bei 1 Lehrplan ist die Schulform nicht bekannt. Er fehlt in dieser Auswahl.");
    expect(wrapper.get("[data-test=holdings-said]").text()).toBe("5 Lehrpläne");

    // another sector has none of them
    await wrapper.get("#holdings-sector").setValue("vocational");
    await flushPromises();
    expect(coverage).toHaveBeenLastCalledWith({ sector: "vocational" });
    expect(router.currentRoute.value.query).toEqual({ bereich: "vocational" });
  });

  it("drops what it does not know of an address", async () => {
    const { coverage } = serve();
    await open({ bereich: "nichts", stufe: "vorschule", fach: "zauberei", land: "DE-XX" });

    expect(coverage).toHaveBeenCalledWith({ sector: "school" });
    expect(shown!.find("table").exists()).toBe(true);
    shown!.unmount();

    // a stage and a school form are asked of schools alone
    await open({ bereich: "vocational", stufe: "primary", schulform: "gymnasium" });
    expect(coverage).toHaveBeenLastCalledWith({ sector: "vocational" });
  });

  it("says what is not counted rightly yet", async () => {
    serve({ ...STOCK, not_counted: 2, older_rules: 1 });
    const wrapper = await open();

    expect(wrapper.text()).toContain("2 Lehrpläne dieses Bildungsbereichs sind noch nicht vollständig eingeordnet.");
    expect(wrapper.text()).toContain("1 Lehrplan dieses Bildungsbereichs ist noch nach früheren Regeln eingeordnet.");
  });

  it("says why the sums are less than their cells, where they are", async () => {
    const countries = "Ein Lehrplan für mehrere Länder steht bei jedem davon. In der Summe zählt er einmal.";
    const subjects = "Ein Lehrplan mit mehreren Fächern steht bei jedem davon. Insgesamt zählt er einmal.";
    const once = lineOf("physik", [cellOf("DE-BY", { here: 1 })]);
    const notes = async (coverage: Coverage) => {
      shown?.unmount();
      vi.restoreAllMocks();
      serve(coverage);
      const text = (await open()).text();
      return [text.includes(countries), text.includes(subjects)];
    };

    expect(await notes(coverageOf([once]))).toEqual([false, false]);
    expect(await notes(coverageOf([{ ...once, cells: [...once.cells, cellOf("DE-HE", { here: 1 })] }], { total: 1 }))).toEqual([true, false]);
    expect(await notes(coverageOf([once, lineOf("chemie", [cellOf("DE-BY", { here: 1 })])], { total: 1 }))).toEqual([false, true]);
  });

  it("calls none of its links the page one is on", async () => {
    serve();
    const wrapper = await open();
    expect(cell(wrapper, "Physik", "Bayern").get("a").attributes("aria-current")).toBeUndefined();
    await cell(wrapper, "Physik", "Bayern").get("a").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-test=back]").attributes("aria-current")).toBeUndefined();
  });

  it("says that the table goes on to the right, while it does", async () => {
    const resized = observeResizes();
    serve();
    const wrapper = await open();
    const more = "Die Tabelle geht nach rechts weiter.";
    expect(wrapper.text()).not.toContain(more);

    scrollsSideways(wrapper.get(".coverage__scroll").element);
    resized();
    await flushPromises();
    expect(wrapper.text()).toContain(more);
    expect(await violations(wrapper.html())).toEqual([]);
    vi.unstubAllGlobals();
  });

  it("is honest while it loads, where nothing lies here and where it fails", async () => {
    const waiting = deferred<Coverage>();
    const { coverage } = serve();
    coverage.mockReturnValueOnce(waiting.promise);
    const wrapper = await open();
    expect(wrapper.get(".loading").text()).toBe(t("holdings.loading"));
    expect(wrapper.find("[data-test=holdings-lead]").exists()).toBe(false);

    waiting.reject(new Error("weg"));
    await flushPromises();
    expect(wrapper.get("[role=alert]").text()).toContain(t("holdings.loadFailed"));
    expect(await violations(wrapper.html())).toEqual([]);

    coverage.mockResolvedValue(coverageOf([]));
    await wrapper.get("[role=alert] button").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Hier liegt noch kein Lehrplan");
    expect(wrapper.text()).toContain("nicht: Es gibt nichts");
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("tells numbers and links by the filter they were counted by while another loads", async () => {
    const { coverage } = serve();
    const wrapper = await open();
    const late = deferred<Coverage>();
    coverage.mockReturnValueOnce(late.promise);
    await wrapper.get("#holdings-stage").setValue("primary");
    await flushPromises();

    expect(wrapper.get("[data-test=holdings-lead]").text()).toMatch(/^Im Bildungsbereich „Schulbildung“ liegen hier 5 Lehrpläne/);
    expect(cell(wrapper, "Physik", "Bayern").get("a").attributes("href")).toBe("/bestand?fach=physik&land=DE-BY");
    late.resolve(structuredClone(STOCK));
    await flushPromises();
    expect(wrapper.get("[data-test=holdings-lead]").text()).toMatch(/^Zu deiner Auswahl im Bildungsbereich „Schulbildung“ liegen hier 5/);
    expect(cell(wrapper, "Physik", "Bayern").get("a").attributes("href")).toBe("/bestand?stufe=primary&fach=physik&land=DE-BY");
  });

  it("says of a selection that it is empty, not of all that is held", async () => {
    serve(coverageOf([], { without_stage: 3 }));
    const wrapper = await open({ stufe: "primary" });

    expect(wrapper.get("h2").text()).toBe("Zu deiner Auswahl liegt hier nichts");
    expect(wrapper.text()).not.toContain("noch kein Lehrplan");
  });

  it("names no number of older editions where it knows none", async () => {
    const { coverage } = serve();
    coverage.mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open({ fach: "physik", land: "DE-NW", aeltere: "1" });

    expect(wrapper.get("[data-test=older]").text()).toBe("Ältere Ausgaben zeigen");
  });

  it("says which facts the register's entries lack that a filter leaves out, and nothing of those asked for as unknown", async () => {
    serve();
    const place = { fach: "physik", land: "DE-SN" };
    const wrapper = await open({ ...place, stufe: "primary", schulform: "none" });
    expect(wrapper.text()).toContain("Einträge, deren Stufe das Register nicht nennt, fehlen in dieser Auswahl.");
    shown?.unmount();

    const unknown = await open({ ...place, stufe: "none" });
    expect(unknown.text()).toContain("Im Register bekannt");
    expect(unknown.text()).not.toContain("fehlen in dieser Auswahl");
  });

  it("falls back to the table for a subject that has no line of its own", async () => {
    const { list } = serve();
    const wrapper = await open({ fach: "ethik", land: "DE-SN" });

    expect(list).not.toHaveBeenCalled();
    expect(wrapper.find("table").exists()).toBe(true);
  });

  it("knows the subjects told under another's line, as the backend groups them", () => {
    const source = readFileSync(join(process.cwd(), "..", "backend", "app", "domain", "subjects.py"), "utf8");
    const listed = source.slice(source.indexOf("SUBJECTS:"), source.indexOf("\n)", source.indexOf("SUBJECTS:")));
    const entries = listed.split("Subject(\"").slice(1).map((entry) => [...`"${entry}`.matchAll(/"([^"]+)"/g)].map(([, value]) => value));
    const keys = entries.map(([key]) => key);
    const finer = entries.filter((words) => words.length > 2 && keys.includes(words.at(-1)!)).map(([key]) => key);

    expect(finer).toContain("ethik");
    expect([...FINER_SUBJECTS].sort()).toEqual(finer.sort());
  });

  it("keeps what it shows where a reading for a filter comes late", async () => {
    const { coverage } = serve();
    const wrapper = await open();
    const late = deferred<Coverage>();
    coverage.mockReturnValueOnce(late.promise);
    await wrapper.get("#holdings-stage").setValue("primary");
    await flushPromises();
    coverage.mockResolvedValueOnce(coverageOf([lineOf("musik", [cellOf("DE-BY", { here: 9 })])]));
    await wrapper.get("#holdings-stage").setValue("");
    await flushPromises();
    late.resolve(coverageOf([lineOf("sport", [cellOf("DE-BY", { here: 1 })])]));
    await flushPromises();

    expect(wrapper.findAll("tbody th").map((one) => one.text())).toEqual(["Musik"]);
  });
});
