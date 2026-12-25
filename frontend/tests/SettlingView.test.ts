import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { messages, t } from "@/i18n/de";
import { refusalText } from "@/refusals";
import { router } from "@/router";

import { describeViolations, violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { deferred } from "./registerEntries";
import { gapsOf, rowOf } from "./settlingFixtures";
import { beginSettling, change, choose, endSettling, fakeTimers, openSettling, press, rowBox, said, server, settle, wait } from "./settlingPage";

const checkAxe = async (whole: string) => {
  // without its main region: the page itself still stands in the document
  const html = whole.replace(/^<main[^>]*>|<\/main>$/g, "");
  vi.useRealTimers();
  expect(describeViolations((await violations(html)) as never)).toEqual("");
};
const frozenIds = () => vi.mocked(api.freezeDocument).mock.calls.map(([id]) => id);

beforeEach(() => beginSettling([gapsOf("g1"), rowOf("o1", { state: "check_owed" }), rowOf("v1", { state: "violations", violations: 2 }), rowOf("r1"), rowOf("r2"), rowOf("f1", { state: "frozen", withdrawn_at: "2026-12-01T10:00:00Z" })]));
afterEach(endSettling);

describe("the page Freigabe in Reihe", () => {
  it("says how many stand where, and shows them under what is to be done", async () => {
    const wrapper = await openSettling();

    expect(wrapper.get("h1").text()).toBe(t("settling.heading"));
    const numbers = wrapper.get("[data-test=numbers]").text();
    expect(numbers).toContain("1 wartet auf die Prüfung");
    expect(numbers).toContain("2 sind bereit zum Festschreiben");
    expect(numbers).not.toContain("gerade geprüft");
    expect(wrapper.findAll("h3").map((one) => one.text())).toEqual(["gaps", "check_owed", "violations", "ready", "frozen"].map((state) => messages.settling.groups[state as api.SettlingState]));
    expect(wrapper.findAll("[data-test=choose]:checked")).toHaveLength(0);
    await checkAxe(wrapper.html());
  });

  it("is loading, then empty", async () => {
    server.rows = [];
    const page = deferred<api.SettlingPage>();
    vi.mocked(api.listSettling).mockReturnValueOnce(page.promise);
    const wrapper = await openSettling();
    expect(wrapper.text()).toContain(t("states.loading"));
    page.resolve({ entries: [], total: 0, limit: 50, offset: 0, iri_base: true });
    await settle();
    expect(wrapper.text()).toContain(t("settling.emptyTitle"));
    await checkAxe(wrapper.html());
  });

  it("says that the list did not come, and asks again", async () => {
    vi.mocked(api.listSettling).mockRejectedValue(new ApiError("network", 0));
    const wrapper = await openSettling();
    expect(wrapper.get("[role=alert]").text()).toContain(t("settling.loadFailed"));
    await checkAxe(wrapper.html());
  });

  it("holds its filter in the address, and says where nothing fits", async () => {
    const wrapper = await openSettling("/freigabe?land=DE-HE");
    expect(wrapper.text()).toContain(t("settling.noMatchTitle"));
    await wrapper.get("[data-test=filter-region]").setValue("DE-NW");
    await settle();
    expect(router.currentRoute.value.query).toEqual({ land: "DE-NW" });
    expect(wrapper.text()).toContain("Lehrplan r1");
  });

  it("without an IRI base says so at the top, locks the second pass, and lets the first go", async () => {
    server.iriBase = false;
    const wrapper = await openSettling();
    expect(wrapper.text()).toContain(t("settling.noIriBase"));
    await choose(wrapper, "Lehrplan r1", "Lehrplan o1");
    await press(wrapper, "start-freeze");
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    await checkAxe(wrapper.html());
    fakeTimers();
    await press(wrapper, "start-check");
    expect(api.startDocumentCheck).toHaveBeenCalledWith("o1");
  });

  it("chooses all without a doubt on one press, and says how many are left", async () => {
    server.rows.push(rowOf("r3", { disagrees: ["subject"] }));
    const wrapper = await openSettling();
    await press(wrapper, "all-freeze");
    expect(said(wrapper)).toContain(t("settling.choose.added", { count: 2, left: 1 }));
    expect(rowBox(wrapper, "Lehrplan r3").element.checked).toBe(false);
    await press(wrapper, "none-freeze");
    expect(wrapper.findAll("[data-test=choose]:checked")).toHaveLength(0);
  });

  it("starts nothing where nothing is chosen, and says so", async () => {
    const wrapper = await openSettling();
    await press(wrapper, "start-freeze");
    expect(said(wrapper)).toContain(t("settling.choose.nowFirst"));
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
  });

  it("follows what it checks, and says what came of it", async () => {
    const wrapper = await openSettling();
    await choose(wrapper, "Lehrplan o1");
    await press(wrapper, "start-check");
    expect(wrapper.text()).toContain(messages.settling.groups.checking);
    change("o1", { state: "ready", checked_run: "x5-new" });
    await wait(5000);
    expect(said(wrapper)).toContain(t("settling.checksDone", { ready: 1, violations: 0, other: 0 }));
    expect(rowBox(wrapper, "Lehrplan o1").element.checked).toBe(false);
  });
});

describe("the question before the second pass", () => {
  it("says how many, which, that it is for good, and how many hold statements nobody looked at", async () => {
    server.rows = Array.from({ length: 7 }, (_, at) => rowOf(`r${at}`, at < 2 ? { statements: { looked_at: 1, all: 9 } } : {}));
    const wrapper = await openSettling();
    await press(wrapper, "all-freeze");
    await press(wrapper, "start-freeze");

    const dialog = wrapper.get("[role=dialog]");
    expect(dialog.text()).toContain(t("settling.freeze.title", { count: 7 }));
    expect(dialog.findAll("li").map((one) => one.text())).toEqual(["Lehrplan r0", "Lehrplan r1", "Lehrplan r2", "Lehrplan r3", "Lehrplan r4"]);
    expect(dialog.text()).toContain(t("settling.freeze.andMore", { count: 2 }));
    expect(dialog.text()).toContain(t("settling.freeze.irrevocable"));
    expect(dialog.text()).toContain(t("settling.freeze.unseen", { count: 2 }));
    expect(document.activeElement).toBe(dialog.get("[data-test=cancel]").element);
    expect(api.freezeDocument).not.toHaveBeenCalled();
    const described = dialog.attributes("aria-describedby")!.split(" ").map((id) => document.getElementById(id)?.textContent).join(" ");
    expect(described).toContain(t("settling.freeze.irrevocable"));
    await checkAxe(wrapper.html());
  });

  it("freezes nothing on no, nor on the second click of a double click", async () => {
    const wrapper = await openSettling();
    await choose(wrapper, "Lehrplan r1");
    await press(wrapper, "start-freeze");
    await wrapper.get("[data-test=confirm]").trigger("click");
    await settle();
    expect(api.freezeDocument).not.toHaveBeenCalled();
    await press(wrapper, "cancel");
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(api.freezeDocument).not.toHaveBeenCalled();
    expect(rowBox(wrapper, "Lehrplan r1").element.checked).toBe(true);
  });

  it("freezes and publishes what was chosen on yes, says what is done and shows why one stopped", async () => {
    vi.mocked(api.freezeDocument).mockRejectedValueOnce(new ApiError("server", 409, "changed_since", "Changed.", { checked_run: "x5-new" }));
    const wrapper = await openSettling();
    await choose(wrapper, "Lehrplan r1", "Lehrplan r2");
    await press(wrapper, "start-freeze");
    await press(wrapper, "confirm");
    await settle();

    expect(frozenIds()).toEqual(["r1", "r2"]);
    const results = wrapper.get("[data-test=results]");
    expect(results.text()).toContain(t("settling.results.freeze", { done: 1, total: 2 }));
    expect(results.text()).toContain(refusalText("changed_since"));
    expect(results.get("a").attributes("href")).toBe("/dokumente/r1");
    expect(said(wrapper)).toContain(t("settling.results.freeze", { done: 1, total: 2 }));
    expect(rowBox(wrapper, "Lehrplan r1").element.checked).toBe(false);
    await checkAxe(wrapper.html());
  });

  // the list is long and the result stands above it: who is still at the button is taken there, who went on is not
  it("brings the keyboard from the button to the result, and leaves it where it went on to", async () => {
    const wrapper = await openSettling();
    await choose(wrapper, "Lehrplan r1");
    wrapper.get<HTMLElement>("[data-test=start-freeze]").element.focus();
    await press(wrapper, "start-freeze");
    await press(wrapper, "confirm");
    expect(document.activeElement?.id).toBe("settling-results");

    await choose(wrapper, "Lehrplan r2");
    await press(wrapper, "start-freeze");
    const elsewhere = wrapper.get<HTMLElement>("h4 a").element;
    const answer = deferred<api.CurriculumDocument>();
    vi.mocked(api.freezeDocument).mockReturnValueOnce(answer.promise);
    await press(wrapper, "confirm");
    elsewhere.focus();
    answer.resolve(documentOf());
    await settle();
    expect(document.activeElement).toBe(elsewhere);
  });

  it("closes where a chosen row changed while it stood, and freezes nothing", async () => {
    const wrapper = await openSettling();
    await choose(wrapper, "Lehrplan r1", "Lehrplan r2");
    change("r1", { rights_status: "unklar" });
    const late = deferred<api.SettlingPage>();
    const real = vi.mocked(api.listSettling).getMockImplementation()!;
    vi.mocked(api.listSettling).mockImplementationOnce(() => late.promise);
    await press(wrapper, "reload");
    await press(wrapper, "start-freeze");
    late.resolve(await real({ state: "gaps" }));
    await settle();

    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(said(wrapper)).toContain(t("settling.questionClosed"));
    expect(api.freezeDocument).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("der Rechtestatus");
  });
});

describe("two chosen rows with the same new work", () => {
  const filled = { missing: ["work"] as api.SettlingMissing[] };
  const open = async (edition = "2020") => {
    server.rows = [gapsOf("a", { ...filled, issuer: "MSB", edition: "2019" }), gapsOf("b", { ...filled, issuer: "msb ", edition })];
    const wrapper = await openSettling();
    await choose(wrapper, "Lehrplan a", "Lehrplan b");
    await press(wrapper, "start-check");
    return wrapper;
  };

  it("are asked about first, and nothing goes before the answer", async () => {
    const wrapper = await open();
    expect(wrapper.get("[role=dialog]").text()).toContain(t("settling.twice.title"));
    expect(wrapper.get("[data-test=confirm]").attributes("disabled")).toBeDefined();
    expect(wrapper.get("[role=dialog] label").text()).toMatch(/Lehrplan a.*MSB.*2019.*Stelle 1 unter/);
    expect(api.setWork).not.toHaveBeenCalled();
    await checkAxe(wrapper.html());
  });

  it("go on with the one that was told, the other chosen no more", async () => {
    const wrapper = await open();
    await wrapper.findAll("[role=dialog] input[type=radio]")[1].setValue();
    await press(wrapper, "confirm");
    expect(vi.mocked(api.setWork).mock.calls.map(([id]) => id)).toEqual(["b"]);
    expect(rowBox(wrapper, "Lehrplan a").element.checked).toBe(false);
  });

  it("go on both as editions of one work", async () => {
    const wrapper = await open();
    await wrapper.findAll("[role=dialog] input[type=radio]")[2].setValue();
    await press(wrapper, "confirm");
    await settle();
    expect(vi.mocked(api.setWork).mock.calls.map(([id, work]) => [id, "work_id" in work])).toEqual([["a", false], ["b", true]]);
  });

  // the second could never be frozen: the first would have its IRI
  it("cannot both go on with the same issuer and edition, and that is said", async () => {
    const wrapper = await open("2019");
    expect(wrapper.findAll("[role=dialog] input[type=radio]")).toHaveLength(2);
    expect(wrapper.get("[role=dialog]").text()).toContain(t("settling.twice.same"));
    await checkAxe(wrapper.html());
  });

  it("stay as they are on no", async () => {
    const wrapper = await open();
    await press(wrapper, "cancel");
    expect(api.setWork).not.toHaveBeenCalled();
    expect(wrapper.findAll("[data-test=choose]:checked")).toHaveLength(2);
  });
});

describe("a frozen row", () => {
  it("is asked about by itself, with its past and its rights, and then published alone", async () => {
    const wrapper = await openSettling();
    await press(wrapper, "publish");
    const dialog = wrapper.get("[role=dialog]");
    expect(dialog.text()).toContain("Lehrplan f1");
    expect(dialog.text()).toContain("01.12.2026");
    expect(dialog.text()).toContain("amtliches Werk");
    await checkAxe(wrapper.html());
    fakeTimers();
    await press(wrapper, "confirm");
    expect(vi.mocked(api.publishDocument).mock.calls).toEqual([["f1", "amtlich"]]);
    expect(api.freezeDocument).not.toHaveBeenCalled();
    expect(wrapper.text()).not.toContain(messages.settling.groups.frozen);
  });
});

describe("a pass under way", () => {
  async function running() {
    const answer = deferred<api.CurriculumDocument>();
    vi.mocked(api.freezeDocument).mockReturnValueOnce(answer.promise);
    const wrapper = await openSettling();
    await choose(wrapper, "Lehrplan r1", "Lehrplan r2");
    await press(wrapper, "start-freeze");
    await press(wrapper, "confirm");
    return { wrapper, answer };
  }

  it("shows how far it is, locks the list, and ends after the row when told to", async () => {
    const { wrapper, answer } = await running();
    expect(wrapper.get("progress").attributes("max")).toBe("2");
    expect(said(wrapper)).toContain(t("settling.pass.freeze", { done: 0, total: 2 }));
    expect(wrapper.text()).toContain(t("settling.row.working"));
    expect(rowBox(wrapper, "Lehrplan o1").attributes("aria-disabled")).toBe("true");
    await checkAxe(wrapper.html());
    fakeTimers();
    await press(wrapper, "stop");
    answer.resolve(documentOf());
    await settle();
    expect(frozenIds()).toEqual(["r1"]);
    expect(wrapper.get("[data-test=results]").text()).toContain(t("settling.results.left", { count: 1 }));
    expect(wrapper.get("[data-test=results]").text()).toContain(t("settling.results.stayed"));
  });

  it("is asked about before the page is left: staying goes on, leaving begins nothing more", async () => {
    const { wrapper, answer } = await running();
    void router.push("/dokumente");
    await settle();
    expect(wrapper.get("[role=dialog]").text()).toContain(t("settling.leave.running", { done: 0, total: 2 }));
    answer.resolve(documentOf());
    await settle();
    expect(frozenIds()).toEqual(["r1"]);
    await press(wrapper, "cancel");
    await settle();
    expect(frozenIds()).toEqual(["r1", "r2"]);
    expect(router.currentRoute.value.name).toBe("settling");
  });

  it("is left on yes, the row under way ended and no other begun", async () => {
    const { wrapper, answer } = await running();
    vi.spyOn(api, "pageDocuments").mockResolvedValue({ entries: [], total: 0, limit: 50, offset: 0 });
    const left = router.push("/dokumente");
    await settle();
    await press(wrapper, "confirm");
    await left;
    answer.resolve(documentOf());
    await settle();
    expect(router.currentRoute.value.name).toBe("documents");
    expect(frozenIds()).toEqual(["r1"]);
  });
});

describe("words not sent yet", () => {
  it("are asked about before the page is left", async () => {
    const wrapper = await openSettling();
    await wrapper.findAll("button").find((one) => one.text() === t("settling.row.edit"))!.trigger("click");
    await wrapper.get("[data-test=row-form] input[type=text]").setValue("Physik neu");
    void router.push("/dokumente");
    await settle();
    expect(wrapper.get("[role=dialog]").text()).toContain(t("settling.leave.drafts", { count: 1 }));
    await press(wrapper, "cancel");
    expect(router.currentRoute.value.name).toBe("settling");
    await wrapper.findAll("button").find((one) => one.text() === t("settling.form.reset"))?.trigger("click");
  });
});
