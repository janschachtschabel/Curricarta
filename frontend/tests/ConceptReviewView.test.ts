// The page of the editors' review of concepts: what it lists, how the list goes on, and what stays as it is read again.
import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";

import { describeViolations, violations } from "./axe";
import { competencyOf, groupOf, proposalOf, serve, uuid } from "./conceptReviewFixtures";
import { OPENER, button, buttonNames, field, focused, items, leavePage, names, page, press, said, type, words } from "./conceptReviewPage";
import { conceptOf } from "./interpretationFixtures";
import { deferred } from "./registerEntries";

const many = (count: number, from = 1) => Array.from({ length: count }, (_, at) => groupOf(`Konzept ${from + at}`, [from + at]));

beforeEach(() => vi.restoreAllMocks());
afterEach(leavePage);

describe("the editors' review of concepts", () => {
  it("names itself and says what confirming means", async () => {
    serve([groupOf("Spannung", [1])]);
    const { wrapper } = await page();

    expect(wrapper.get("h1").text()).toBe("Konzepte prüfen");
    expect(wrapper.text()).toContain("gilt das Konzept für alle Dokumente und bekommt eine dauerhafte Adresse");
    expect(wrapper.get("h2").text()).toBe(t("conceptReview.list.heading"));
  });

  it("shows what is proposed with each place it is named, leading to its row", async () => {
    const spelled = proposalOf(2, "spannung", {
      links: 3,
      passages: [{ statement_id: null, node_id: "n2", action_text: null, object_text: null }, { statement_id: "s9", node_id: null, action_text: null, object_text: null }],
    });
    serve([{ ...groupOf("Spannung", [1]), proposals: [proposalOf(1, "Spannung"), spelled], count: 2 }]);
    const { wrapper } = await page();

    const [item] = items(wrapper);
    expect(item.get("h3").text()).toContain("Inhalt");
    expect(item.text()).toContain("2 Vorschläge");
    expect(item.text()).toContain("Lehrplan d1");
    expect(item.findAll("a").map((link) => [words(link), link.attributes("href")])).toEqual([
      ["Fundstelle 1: messen – die Spannung (neuer Tab)", "/dokumente/d1/baum?zeile=statement:s1"],
      ["Fundstelle 1: Titel eines Abschnitts (neuer Tab)", "/dokumente/d2/baum?zeile=node:n2"],
      ["Fundstelle 2: Aussage (neuer Tab)", "/dokumente/d2/baum?zeile=statement:s9"],
    ]);
    expect(words(item)).toContain("dort „spannung“");
    expect(item.text()).toContain("und 1 weitere Fundstelle");
    // how sure the interpretation was tells an editor nothing here
    expect(item.text()).not.toContain("Sicherheit");
    await press(item, OPENER);
    expect([field(item, "Bezeichnung").element.value, field(item, "Zusatz").element.value]).toEqual(["Spannung", ""]);
    expect(field(item, "Granularität").findAll("option").map((one) => one.text())).toEqual(["nicht festgelegt", "Begriff", "Thema"]);
  });

  it("tells a competency from a content in words, with its operator and its content", async () => {
    serve([competencyOf("Spannung messen", 1, conceptOf("k1", "Spannung", { state: "confirmed", qualifier: "Elektrik" }))]);
    const { wrapper } = await page();

    const [item] = items(wrapper);
    expect(item.get("h3").text()).toContain("Kompetenz");
    const facts = item.findAll("dl > div").map((one) => one.text());
    expect(facts[0]).toBe("Operatormessen");
    expect(facts[1]).toMatch(/^Inhalt\s*Spannung \(Elektrik\)/);
    // its content is as fine as it is: a competency has no granularity of its own
    expect(item.find("select").exists()).toBe(false);
  });

  it("marks a label in another language, and shows what people typed as text", async () => {
    const english = proposalOf(1, "<b>voltage</b>", { language: "en" });
    serve([groupOf("<b>voltage</b>", [1], { proposals: [english] }), groupOf("Strom", [2])]);
    const { wrapper } = await page();

    const [foreign, german] = wrapper.findAll("article h3 bdi");
    expect([foreign.attributes("lang"), german.attributes("lang")]).toEqual(["en", undefined]);
    expect(foreign.text()).toBe("<b>voltage</b>");
    expect(wrapper.find("article b").exists()).toBe(false);
    await press(items(wrapper)[0], OPENER);
    expect(field(items(wrapper)[0], "Bezeichnung").attributes("lang")).toBe("en");
  });

  it("says in its head line what it is, how fine and how often, and where beside each document's button", async () => {
    serve([groupOf("Spannung", [1, 2])]);
    const { wrapper } = await page();

    const head = items(wrapper)[0].get(".proposal-facts__head");
    expect(head.get("h3").text()).toContain("Spannung");
    expect(head.text()).toContain("Inhalt");
    expect(head.text()).toContain("Granularität: Begriff");
    expect(head.text()).toContain("2 Vorschläge");
    const [document] = items(wrapper)[0].findAll(".passages__documents > li");
    expect(buttonNames(document)).toEqual(["Einzeln ändern"]);
  });

  it("shows a few documents first, and all on the reader's word", async () => {
    serve([groupOf("Spannung", [1, 2, 3, 4, 5])]);
    const { wrapper } = await page();
    expect(wrapper.findAll("article a")).toHaveLength(3);

    await press(wrapper, "Alle 5 Dokumente zeigen");

    expect(wrapper.findAll("article a")).toHaveLength(5);
    expect(button(wrapper, "Weniger zeigen").attributes("aria-expanded")).toBe("true");
  });

  it("says when there are more proposals than one decision takes, and how to go on", async () => {
    serve([groupOf("Spannung", [1, 2], { count: 700 }), groupOf("Strom", [3])]);
    const { wrapper } = await page();

    expect(items(wrapper)[0].text()).toContain("Hier stehen die 2 ältesten");
    expect(items(wrapper)[0].text()).toContain("Die übrigen stehen danach weiter hinten in der Liste.");
    expect(items(wrapper)[1].text()).not.toContain("ältesten");
  });
});

describe("the list's states", () => {
  it("waits, and says why there is nothing to review", async () => {
    const answer = deferred<api.ProposalPage>();
    vi.spyOn(api, "listProposals").mockReturnValue(answer.promise);
    const { wrapper } = await page();
    expect(wrapper.text()).toContain(t("conceptReview.list.loading"));

    answer.resolve({ groups: [], next: null, documents: {}, granularities: [], labels: {} });
    await flushPromises();

    expect(wrapper.get("h3").text()).toBe("Nichts zu prüfen");
    expect(wrapper.text()).toContain("wenn jemand in einem Dokument ein Konzept vorschlägt, und, sofern die Deutung eingeschaltet ist");
    expect(buttonNames(wrapper)).toEqual([]);
  });

  it("says that it did not come, and tries again with the keyboard at its heading", async () => {
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.listProposals).mockRejectedValueOnce(new ApiError("server", 503, "service_unavailable"));
    const { wrapper } = await page();
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("service_unavailable"));

    await press(wrapper, t("states.retry"));

    expect(names(wrapper)).toEqual(["Spannung"]);
    expect(focused()).toBe(t("conceptReview.list.heading"));
  });

  it("says whose page it is where the role went meanwhile, and offers nothing that would not help", async () => {
    vi.spyOn(api, "listProposals").mockRejectedValue(new ApiError("forbidden", 403, "not_editor"));
    const { wrapper } = await page();

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("not_editor"));
    expect(buttonNames(wrapper)).toEqual([]);
  });
});

describe("the list as it goes on", () => {
  it("loads another page past the last key, the keyboard to the first it brought", async () => {
    serve(many(23));
    const { wrapper, router } = await page();
    expect(names(wrapper)).toHaveLength(20);

    await press(wrapper, "Weitere laden");

    expect(api.listProposals).toHaveBeenLastCalledWith({ after: uuid(20), limit: 20 });
    expect(names(wrapper)).toHaveLength(23);
    expect(focused()).toContain("Konzept 21");
    expect(wrapper.text()).not.toContain("Weitere laden");
    // the place for a reload
    expect(router.currentRoute.value.query.ab).toBe(uuid(20));
  });

  it("finds the place again after a reload, says so, and leads back to the start", async () => {
    serve(many(23));
    const { wrapper, router } = await page(`/konzepte?ab=${uuid(20)}`);
    expect(names(wrapper)).toEqual(["Konzept 21", "Konzept 22", "Konzept 23"]);
    expect(wrapper.text()).toContain("Die Liste beginnt dort, wo du zuletzt warst.");

    await press(wrapper, "Von vorn anzeigen");

    expect(names(wrapper)[0]).toBe("Konzept 1");
    expect(router.currentRoute.value.query.ab).toBeUndefined();
    expect(focused()).toBe(t("conceptReview.list.heading"));
  });

  it("starts from the beginning where the address names no key", async () => {
    serve(many(2));
    await page("/konzepte?ab=nichts");

    expect(api.listProposals).toHaveBeenCalledWith({ after: null, limit: 20 });
  });

  it("offers the start where nothing is left from the place on", async () => {
    serve(many(2));
    const { wrapper } = await page(`/konzepte?ab=${uuid(9)}`);
    expect(wrapper.text()).toContain("Ab hier ist kein Vorschlag mehr offen.");
    expect(wrapper.text()).not.toContain("Nichts zu prüfen");

    await press(wrapper, "Von vorn anzeigen");

    expect(names(wrapper)).toHaveLength(2);
  });

  it("says that a further page did not come, and tries again", async () => {
    serve(many(21));
    const { wrapper } = await page();
    vi.mocked(api.listProposals).mockRejectedValueOnce(new ApiError("network", 0));

    await press(wrapper, "Weitere laden");
    expect(wrapper.text()).toContain(t("conceptReview.list.moreFailed"));
    expect(names(wrapper)).toHaveLength(20);

    await press(wrapper, t("states.retry"));
    expect(names(wrapper)).toHaveLength(21);
    expect(wrapper.text()).not.toContain(t("conceptReview.list.moreFailed"));
  });

  it("is read again after a decision as far as it was shown, what was typed elsewhere kept", async () => {
    serve(many(45));
    const { wrapper } = await page();
    await press(wrapper, "Weitere laden");
    await type(items(wrapper)[30], "Zusatz", "Elektrik");

    await press(items(wrapper)[0], "Verwerfen");

    expect(names(wrapper)[0]).toBe("Konzept 2");
    expect(names(wrapper).length).toBeGreaterThanOrEqual(39);
    expect(field(items(wrapper)[29], "Zusatz").element.value).toBe("Elektrik");
    expect(focused()).toContain("Konzept 2");
  });

  it("drops a reading that began before a decision: what was decided does not come back", async () => {
    const server = serve(many(3));
    const { wrapper } = await page();
    const old = deferred<api.ProposalPage>();
    const before = await api.listProposals({ after: null, limit: 20 });
    const now = deferred<api.ProposalPage>();
    vi.mocked(api.listProposals).mockReturnValueOnce(old.promise).mockReturnValueOnce(now.promise);
    await press(items(wrapper)[0], "Verwerfen"); // read again, not answered yet
    await press(items(wrapper)[0], "Verwerfen");

    old.resolve(before);
    await flushPromises();
    expect(names(wrapper), "while the reading after it is under way").toEqual(["Konzept 3"]);

    now.resolve({ ...before, groups: structuredClone(server.groups) });
    await flushPromises();
    expect(names(wrapper)).toEqual(["Konzept 3"]);
  });

  it("keeps what is shown where it cannot be read again, and says that it may be old", async () => {
    serve(many(3));
    const { wrapper } = await page();
    vi.mocked(api.listProposals).mockRejectedValueOnce(new ApiError("network", 0));

    await press(items(wrapper)[0], "Verwerfen");

    expect(names(wrapper)).toEqual(["Konzept 2", "Konzept 3"]);
    expect(wrapper.text()).toContain(t("conceptReview.list.reloadFailed"));
    await press(wrapper, t("states.retry"));
    expect(wrapper.text()).not.toContain(t("conceptReview.list.reloadFailed"));
  });
});

describe("a place a concept is named", () => {
  it("opens beside the list, which keeps what was decided, and signed in as here", async () => {
    serve(many(2));
    const { wrapper, router } = await page();
    await press(items(wrapper)[0], "Verwerfen");

    const link = items(wrapper)[0].get("a");
    expect(link.attributes("target")).toBe("_blank");
    // the token is the tab's own (sessionStorage): only a tab with an opener gets a copy of it
    expect(link.attributes("rel")).toBe("opener");
    await link.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.name).toBe("concepts");
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
  });
});

describe("the page left", () => {
  it("says before that nothing can be taken back afterwards, and asks while something can", async () => {
    serve(many(3));
    const { wrapper, router } = await page();
    expect(wrapper.text()).toContain("bis du die Seite verlässt");
    await press(items(wrapper)[0], "Verwerfen");

    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    expect(unload.defaultPrevented).toBe(true);
    void router.push("/elsewhere");
    await flushPromises();
    const dialog = wrapper.get("[role=dialog]");
    expect(dialog.text()).toContain(t("conceptReview.leave.decided"));
    expect(dialog.text()).not.toContain("eingegeben");
    await press(dialog, t("conceptReview.leave.anyway"));
    expect(router.currentRoute.value.name).toBe("elsewhere");
  });

  it("asks one question of what was typed and what was decided", async () => {
    serve(many(3));
    const { wrapper, router } = await page();
    await press(items(wrapper)[0], "Verwerfen");
    await type(items(wrapper)[0], "Zusatz", "Elektrik");

    void router.push("/elsewhere");
    await flushPromises();
    expect(wrapper.findAll("[role=dialog]")).toHaveLength(1);
    const dialog = wrapper.get("[role=dialog]");
    expect(dialog.text()).toContain("eingegeben");
    expect(dialog.text()).toContain(t("conceptReview.leave.decided"));
    await press(dialog, t("conceptReview.leave.confirm"));
    expect(router.currentRoute.value.name).toBe("elsewhere");
  });

  it("asks nothing once what was decided is taken back", async () => {
    serve(many(3));
    const { wrapper, router } = await page();
    await press(items(wrapper)[0], "Verwerfen");
    await press(wrapper, "Zurücknehmen");

    await router.push("/elsewhere");
    expect(router.currentRoute.value.name).toBe("elsewhere");
  });

  it("asks where something typed is not saved, and stays on the reader's word", async () => {
    serve(many(2));
    const { wrapper, router } = await page();
    await type(items(wrapper)[0], "Zusatz", "Elektrik");

    void router.push("/elsewhere");
    await flushPromises();
    await press(wrapper.get("[role=dialog]"), t("conceptReview.leave.cancel"));
    expect(router.currentRoute.value.name).toBe("concepts");
    expect(field(items(wrapper)[0], "Zusatz").element.value).toBe("Elektrik");

    void router.push("/elsewhere");
    await flushPromises();
    await press(wrapper.get("[role=dialog]"), t("conceptReview.leave.confirm"));
    expect(router.currentRoute.value.name).toBe("elsewhere");
  });

  it("asks nothing once what was typed is decided on", async () => {
    serve(many(2));
    const { wrapper, router } = await page();
    await type(items(wrapper)[0], "Zusatz", "Elektrik");
    await press(items(wrapper)[0], "Bestätigen");

    await router.push("/elsewhere");

    expect(router.currentRoute.value.name).toBe("elsewhere");
  });
});

it("has no violation axe finds, with every part of it open", async () => {
  serve([
    groupOf("Spannung", [1, 2], { confirmed: conceptOf("k1", "Spannung", { state: "confirmed" }) }),
    competencyOf("Strom messen", 3, conceptOf(uuid(9), "Strom")),
    ...many(2, 4),
  ]);
  vi.spyOn(api, "getConcept").mockImplementation(() => Promise.reject(new ApiError("network", 0)));
  const { wrapper } = await page();
  await press(items(wrapper)[3], "Verwerfen");
  await press(items(wrapper)[0], "Mit einem anderen zusammenführen");
  await press(items(wrapper)[2], "Einzeln ändern");
  expect(said(wrapper)).toContain("Verworfen");

  const found = await violations(wrapper.html());

  expect(found, describeViolations(found)).toEqual([]);
});
