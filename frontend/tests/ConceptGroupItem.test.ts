// The editors' decisions on a proposed concept, on the page they are made on (ConceptGroupItem, ConceptMergeForm).
import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";

import { TERM, TOPIC, competencyOf, conceptRead, groupOf, proposalOf, serve, uuid } from "./conceptReviewFixtures";
import { OPENER, button, buttonNames, decisions, field, focused, items, leavePage, names, page, press, said, type, words } from "./conceptReviewPage";
import { conceptOf, hitOf } from "./interpretationFixtures";

const refused = (code: string, details: Record<string, unknown> = {}) => new ApiError("server", 409, code, "English.", details);
const SPANNUNG = () => conceptOf("k1", "Spannung", { state: "confirmed" });

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "getConcept").mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { qualifier: "Elektrik" })));
});

afterEach(() => {
  vi.useRealTimers();
  leavePage();
});

describe("a decision", () => {
  it("confirms the proposals shown, each as it was seen, under what was typed", async () => {
    serve([groupOf("Spannung", [1, 2]), groupOf("Strom", [3])]);
    const { wrapper } = await page();
    const [item] = items(wrapper);
    await type(item, "Bezeichnung", "elektrische Spannung");
    await type(item, "Zusatz", "Elektrik");
    await type(item, "Granularität", TOPIC);

    await press(item, "Bestätigen");

    expect(api.confirmProposals).toHaveBeenCalledExactlyOnceWith(
      [
        { id: uuid(1), revision: 1 },
        { id: uuid(2), revision: 1 },
      ],
      { label: "elektrische Spannung", qualifier: "Elektrik", granularity: TOPIC },
    );
    expect(names(wrapper)).toEqual(["Strom"]);
    expect(said(wrapper)).toBe("„elektrische Spannung (Elektrik)“ ist bestätigt und gilt jetzt für alle Dokumente.");
  });

  it("on an area says what it is, and confirms it by its name alone", async () => {
    const proposals = [proposalOf(1, "Urteilskompetenz", { granularity: null })];
    serve([groupOf("Urteilskompetenz", [1], { concept_class: "area", proposals })]);
    const { wrapper } = await page();
    const [item] = items(wrapper);
    expect(words(item)).toContain("Bereich");

    await press(item, "Bestätigen");

    expect(api.confirmProposals).toHaveBeenCalledExactlyOnceWith([{ id: uuid(1), revision: 1 }], { label: "Urteilskompetenz", qualifier: "", granularity: null });
    expect(names(wrapper)).toEqual([]);
  });

  it("moves the focus to the next group after a decision", async () => {
    serve([groupOf("Spannung", [1]), groupOf("Strom", [2]), groupOf("Kraft", [3])]);
    const { wrapper } = await page();

    await press(items(wrapper)[1], "Verwerfen");
    expect(focused()).toContain("Kraft");
    await press(items(wrapper)[1], "Bestätigen");
    // none left after it: the list's heading
    expect(focused()).toBe(t("conceptReview.list.heading"));
    await press(items(wrapper)[0], "Verwerfen");
    expect(focused()).toBe(t("conceptReview.list.heading"));
    expect(wrapper.text()).toContain("Nichts zu prüfen");
  });

  it("is sent once, however often it is pressed, and leaves the keyboard where it went meanwhile", async () => {
    serve([groupOf("Spannung", [1]), groupOf("Strom", [2]), groupOf("Kraft", [3])]);
    const { wrapper } = await page();
    const [first, , last] = items(wrapper);
    await press(last, OPENER);
    const reject = first.findAll("button").find((one) => one.text() === "Verwerfen");

    void reject?.trigger("click");
    void reject?.trigger("click");
    field(last, "Bezeichnung").element.focus();
    await flushPromises();

    expect(api.rejectProposals).toHaveBeenCalledTimes(1);
    expect(names(wrapper)).toEqual(["Strom", "Kraft"]);
    expect(document.activeElement).toBe(field(items(wrapper)[1], "Bezeichnung").element);
  });

  it("on more proposals than one takes says it for those shown; the others follow", async () => {
    serve([groupOf("Spannung", [1, 2], { count: 3 })]);
    const { wrapper } = await page();

    await press(items(wrapper)[0], "Verwerfen");

    expect(api.rejectProposals).toHaveBeenCalledExactlyOnceWith([
      { id: uuid(1), revision: 1 },
      { id: uuid(2), revision: 1 },
    ]);
  });
});

describe("a proposal whose label is a concept already", () => {
  it("offers to merge where the label is already a concept", async () => {
    serve([groupOf("Spannung", [1, 2], { confirmed: SPANNUNG() }), groupOf("Strom", [3])]);
    const { wrapper } = await page();
    const [item] = items(wrapper);
    expect(words(item)).toContain("Als bestätigtes Konzept gibt es das schon:");
    const actions = buttonNames(item).map((one) => one.replace(/[\u2068\u2069]/g, "")).filter((one) => /zusammenführen|estätigen|erwerfen/.test(one));
    expect(actions).toEqual(["Mit „Spannung“ zusammenführen", "Als eigenes Konzept bestätigen", "Verwerfen", "Mit einem anderen zusammenführen", OPENER]);

    await press(item, item.findAll("button").find((one) => words(item) && one.text().startsWith("Mit „"))?.text() ?? "");

    expect(vi.mocked(api.mergeConcept).mock.calls).toEqual([
      [{ id: uuid(1), revision: 1 }, "k1"],
      [{ id: uuid(2), revision: 1 }, "k1"],
    ]);
    expect(names(wrapper)).toEqual(["Strom"]);
    expect(focused()).toContain("Strom");
    expect(said(wrapper)).toBe("„Spannung“ ist mit „Spannung“ zusammengeführt.");
  });

  it("offers a competency nothing but merging or turning down: its twin has its operator and content", async () => {
    const twin = conceptOf("k5", "Spannung messen", { state: "confirmed", concept_class: "competency" });
    serve([competencyOf("Spannung messen", 1, SPANNUNG(), { confirmed: twin })]);
    const { wrapper } = await page();

    expect(items(wrapper)[0].find("[type=submit]").exists()).toBe(false);
    expect(buttonNames(items(wrapper)[0])).not.toContain(OPENER);
    expect(buttonNames(items(wrapper)[0])).toContain("Verwerfen");
  });

  it("says how far it came where not all were merged, and keeps the rest to go on with", async () => {
    const server = serve([groupOf("Spannung", [1, 2, 3], { confirmed: SPANNUNG() })]);
    const { wrapper } = await page();
    vi.mocked(api.mergeConcept).mockImplementation((seen) => {
      if (seen.id === uuid(2)) return Promise.reject(new ApiError("network", 0));
      server.take([seen]);
      return Promise.resolve(conceptRead(seen.id, "Spannung", { state: "merged", revision: 2 }));
    });

    await press(items(wrapper)[0], items(wrapper)[0].findAll("button").find((one) => one.text().startsWith("Mit „"))?.text() ?? "");

    expect(items(wrapper)[0].get("[role=alert]").text()).toContain("Nur 1 von 3 Vorschlägen zusammengeführt.");
    expect(items(wrapper)[0].text()).toContain("2 Vorschläge");
    // what was merged can be taken back
    expect(decisions(wrapper).text()).toContain("Zurücknehmen");
  });
});

describe("a concept to merge into", () => {
  it("is searched among the confirmed ones of its class, chosen, and merged into on the next press", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const find = vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k7", "Spannung", { qualifier: "Elektrik" })]));
    serve([groupOf("el. Spannung", [1])]);
    const { wrapper } = await page();
    const [item] = items(wrapper);

    await press(item, "Mit vorhandenem zusammenführen");
    await item.get("[role=combobox]").setValue("Spann");
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
    expect(find).toHaveBeenCalledExactlyOnceWith("Spann", { documentId: undefined, conceptClass: "content", limit: 20 });
    await item.get("[role=option]").trigger("click");
    await flushPromises();
    expect(api.mergeConcept).not.toHaveBeenCalled();
    expect(item.text()).toContain("Spannung (Elektrik)");
    // the search went, the keyboard goes on
    expect(focused()).toBe("Zusammenführen");
    await press(item, "Zusammenführen");

    expect(api.mergeConcept).toHaveBeenCalledExactlyOnceWith({ id: uuid(1), revision: 1 }, "k7");
    expect(said(wrapper)).toBe("„el. Spannung“ ist mit „Spannung (Elektrik)“ zusammengeführt.");
  });

  it("is chosen anew where the server refuses it", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k7", "Strom")]));
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.mergeConcept).mockRejectedValue(refused("merge_ring"));
    const { wrapper } = await page();
    const [item] = items(wrapper);
    await press(item, "Mit vorhandenem zusammenführen");
    await item.get("[role=combobox]").setValue("Strom");
    await vi.advanceTimersByTimeAsync(300);
    await item.get("[role=option]").trigger("click");
    await flushPromises();

    await press(item, "Zusammenführen");
    expect(item.get("[role=alert]").text()).toContain(refusalText("merge_ring"));
    await press(item, "Anderes wählen");

    expect(document.activeElement).toBe(item.get("[role=combobox]").element);
  });

  it("is let go with the keyboard back on its button", async () => {
    serve([groupOf("Spannung", [1])]);
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Mit vorhandenem zusammenführen");

    await press(items(wrapper)[0], "Abbrechen");

    expect(items(wrapper)[0].find("[role=combobox]").exists()).toBe(false);
    expect(focused()).toBe("Mit vorhandenem zusammenführen");
  });
});

describe("a refusal", () => {
  it("keeps what was typed after a refusal, and leads to the concept named or to the qualifier", async () => {
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.confirmProposals).mockRejectedValue(refused("concept_exists", { concept_id: "k9" }));
    const { wrapper } = await page();
    const [item] = items(wrapper);
    await type(item, "Bezeichnung", "elektrische Spannung");

    await press(item, "Bestätigen");

    expect(field(item, "Bezeichnung").element.value).toBe("elektrische Spannung");
    expect(item.get("[role=alert]").text()).toContain(refusalText("concept_exists"));
    expect(words(item)).toContain("Spannung (Elektrik)");
    await press(item, "Zusatz eingeben");
    expect(document.activeElement).toBe(field(item, "Zusatz").element);

    await press(item, item.findAll("button").find((one) => one.text().startsWith("Mit „"))?.text() ?? "");
    expect(api.mergeConcept).toHaveBeenCalledExactlyOnceWith({ id: uuid(1), revision: 1 }, "k9");
  });

  it("of a competency there is already leads to merging alone: no qualifier would help", async () => {
    serve([competencyOf("Spannung messen", 1, SPANNUNG())]);
    vi.mocked(api.confirmProposals).mockRejectedValue(refused("competency_exists", { concept_id: "k9" }));
    const { wrapper } = await page();

    await press(items(wrapper)[0], "Bestätigen");

    expect(items(wrapper)[0].text()).toContain(refusalText("competency_exists"));
    expect(buttonNames(items(wrapper)[0])).not.toContain("Zusatz eingeben");
    expect(words(items(wrapper)[0])).toContain("Mit „Spannung (Elektrik)“ zusammenführen");
  });

  it("of a proposal changed meanwhile reads the list again and keeps what was typed", async () => {
    const server = serve([groupOf("Spannung", [1, 2])]);
    const { wrapper } = await page();
    await type(items(wrapper)[0], "Zusatz", "Elektrik");
    // the oldest was decided on by another, the other changed
    server.groups = [groupOf("Spannung", [2])];
    server.groups[0].proposals[0].revision = 5;
    vi.mocked(api.confirmProposals).mockRejectedValueOnce(refused("stale_revision", { stale: [{ kind: "concept", id: uuid(1), current: 2 }] }));

    await press(items(wrapper)[0], "Bestätigen");
    expect(items(wrapper)[0].get("[role=alert]").text()).toBe(t("conceptReview.failed.meanwhile"));
    expect(field(items(wrapper)[0], "Zusatz").element.value).toBe("Elektrik");
    await press(items(wrapper)[0], "Bestätigen");

    expect(api.confirmProposals).toHaveBeenLastCalledWith([{ id: uuid(2), revision: 5 }], { label: "Spannung", qualifier: "Elektrik", granularity: TERM });
  });

  it("of one decided on by another says that it is gone from the list", async () => {
    const server = serve([groupOf("Spannung", [1]), groupOf("Strom", [2])]);
    const { wrapper } = await page();
    server.groups = [groupOf("Strom", [2])];
    vi.mocked(api.rejectProposals).mockRejectedValueOnce(refused("concept_decided", { concept_id: uuid(1), state: "confirmed" }));

    await press(items(wrapper)[0], "Verwerfen");

    expect(names(wrapper)).toEqual(["Strom"]);
    expect(said(wrapper)).toContain("„Spannung“ steht nicht mehr in der Liste");
    expect(focused()).toContain("Strom");
  });

  it("of a field stands at the field, the keyboard there", async () => {
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.confirmProposals).mockRejectedValue(new ApiError("server", 422, "invalid_field", "English.", { field: "qualifier", problem: "required" }));
    const { wrapper } = await page();
    const [item] = items(wrapper);

    await press(item, "Bestätigen");

    const control = field(item, "Zusatz");
    expect(control.attributes("aria-invalid")).toBe("true");
    expect(document.getElementById(control.attributes("aria-describedby")?.split(" ").pop() ?? "")?.textContent).toContain(
      t("documents.tree.problems.required"),
    );
    expect(document.activeElement).toBe(control.element);
  });

  it("of an empty label is said before anything is sent", async () => {
    serve([groupOf("Spannung", [1])]);
    const { wrapper } = await page();
    await type(items(wrapper)[0], "Bezeichnung", "  ");

    await press(items(wrapper)[0], "Bestätigen");

    expect(api.confirmProposals).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(field(items(wrapper)[0], "Bezeichnung").element);
  });

  it("for want of an address says whom to ask", async () => {
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.confirmProposals).mockRejectedValue(refused("no_iri_base"));
    const { wrapper } = await page();

    await press(items(wrapper)[0], "Bestätigen");

    expect(items(wrapper)[0].get("[role=alert]").text()).toContain(refusalText("no_iri_base"));
  });
});

describe("a competency whose content is not confirmed", () => {
  it("leads to its content instead of a button that would be refused", async () => {
    serve([groupOf("Strom", [1]), groupOf("Spannung", [2]), competencyOf("Spannung messen", 3, conceptOf(uuid(2), "Spannung"))]);
    const { wrapper } = await page();
    const item = items(wrapper)[2];
    expect(item.text()).toContain(t("conceptReview.item.contentOpen"));
    expect(buttonNames(item)).not.toContain("Bestätigen");

    await press(item, "Zum Inhalt");

    expect(focused()).toContain("Spannung");
    expect(focused()).toContain("Inhalt");
  });

  it("finds a content that stands before where the list begins", async () => {
    serve([groupOf("Spannung", [2]), competencyOf("Spannung messen", 30, conceptOf(uuid(2), "Spannung"))]);
    const { wrapper } = await page(`/konzepte?ab=${uuid(20)}`);
    expect(names(wrapper)).toEqual(["Spannung messen", "Spannung"].slice(0, 1));

    await press(items(wrapper)[0], "Zum Inhalt");

    expect(names(wrapper)).toEqual(["Spannung", "Spannung messen"]);
    expect(focused()).toContain("Inhalt");
  });

  it("takes the content's rejection back where that stands in the way", async () => {
    const server = serve([competencyOf("Spannung messen", 3, conceptOf(uuid(2), "Spannung", { state: "rejected" }))]);
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "rejected", revision: 4 })));
    const { wrapper } = await page();
    vi.mocked(api.reopenProposals).mockImplementation(() => {
      server.groups = [groupOf("Spannung", [2]), competencyOf("Spannung messen", 3, conceptOf(uuid(2), "Spannung"))];
      return Promise.resolve({ revisions: [{ id: uuid(2), revision: 5 }] });
    });

    await press(items(wrapper)[0], "Verwerfen des Inhalts zurücknehmen");

    expect(api.reopenProposals).toHaveBeenCalledExactlyOnceWith([{ id: uuid(2), revision: 4 }]);
    expect(names(wrapper)).toEqual(["Spannung", "Spannung messen"]);
    expect(focused()).toContain("Inhalt");
  });

  it("learns it from the refusal where the content was taken back meanwhile", async () => {
    const server = serve([competencyOf("Spannung messen", 3, SPANNUNG())]);
    const { wrapper } = await page();
    server.groups = [groupOf("Spannung", [2]), competencyOf("Spannung messen", 3, conceptOf(uuid(2), "Spannung"))];
    vi.mocked(api.confirmProposals).mockRejectedValueOnce(refused("content_not_confirmed", { concept_id: uuid(2) }));

    await press(items(wrapper)[0], "Bestätigen");

    expect(items(wrapper)[1].get("[role=alert]").text()).toContain(refusalText("content_not_confirmed"));
    expect(buttonNames(items(wrapper)[1])).toContain("Zum Inhalt");
  });
});

describe("the fields of a proposal", () => {
  const opened = (item: ReturnType<typeof items>[number]) => button(item, OPENER).attributes("aria-expanded");

  it("are closed until asked for, the decisions in one row; confirming takes them as proposed", async () => {
    serve([groupOf("Spannung", [1])]);
    const { wrapper } = await page();
    const [item] = items(wrapper);
    expect(item.find("input, select").exists()).toBe(false);
    expect(opened(item)).toBe("false");
    expect(buttonNames(item).slice(-4)).toEqual(["Bestätigen", "Verwerfen", "Mit vorhandenem zusammenführen", OPENER]);
    const row = button(item, "Bestätigen").element.parentElement;
    for (const name of ["Verwerfen", "Mit vorhandenem zusammenführen"]) expect(button(item, name).element.parentElement).toBe(row);

    await press(item, "Bestätigen");

    expect(vi.mocked(api.confirmProposals).mock.calls[0][1]).toEqual({ label: "Spannung", qualifier: "", granularity: TERM });
  });

  it("keep what was typed when closed, which says so and is what is confirmed", async () => {
    serve([groupOf("Spannung", [1])]);
    const { wrapper } = await page();
    const [item] = items(wrapper);
    await type(item, "Zusatz", "Elektrik");
    expect(item.text()).not.toContain("noch nicht gespeichert");

    await press(item, OPENER);
    expect(item.find("input").exists()).toBe(false);
    const note = document.getElementById(button(item, OPENER).attributes("aria-describedby") ?? "");
    expect(note?.textContent).toContain("Geändert, noch nicht gespeichert");
    await press(item, OPENER);
    expect(field(item, "Zusatz").element.value).toBe("Elektrik");
    await press(item, OPENER);
    await press(item, "Bestätigen");

    expect(vi.mocked(api.confirmProposals).mock.calls[0][1].qualifier).toBe("Elektrik");
  });

  it("open by themselves at a refusal's field and at the way to the qualifier", async () => {
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.confirmProposals)
      .mockRejectedValueOnce(refused("concept_exists", { concept_id: "k9" }))
      .mockRejectedValueOnce(new ApiError("server", 422, "invalid_field", "English.", { field: "label", problem: "required" }));
    const { wrapper } = await page();
    const [item] = items(wrapper);
    await press(item, "Bestätigen");
    expect(opened(item)).toBe("false");
    await press(item, "Zusatz eingeben");
    expect(document.activeElement).toBe(field(item, "Zusatz").element);
    await press(item, OPENER);

    await press(item, "Bestätigen");

    expect(opened(item)).toBe("true");
    expect(document.activeElement).toBe(field(item, "Bezeichnung").element);
  });

  it("stay closed where the proposals differ in granularity until confirming asks", async () => {
    const proposals = [proposalOf(1, "Spannung"), proposalOf(2, "Spannung", { granularity: TOPIC })];
    serve([groupOf("Spannung", [1, 2], { proposals })]);
    const { wrapper } = await page();
    const [item] = items(wrapper);
    expect(opened(item)).toBe("false");

    await press(item, "Bestätigen");

    expect(api.confirmProposals).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(field(item, "Granularität").element);
  });
});
