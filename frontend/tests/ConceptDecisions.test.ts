// What the editors decided on this visit, each with the way back (ConceptDecisions), and one concept read and changed
// (ConceptEditor).
import type { VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";

import { TERM, conceptRead, groupOf, serve, uuid } from "./conceptReviewFixtures";
import { button, buttonNames, decisions, field, focused, items, leavePage, names, page, press, said, type, words } from "./conceptReviewPage";
import { conceptOf } from "./interpretationFixtures";

const refused = (code: string, details: Record<string, unknown> = {}) => new ApiError("server", 409, code, "English.", details);
const TWIN = () => conceptOf("k1", "Spannung", { state: "confirmed", qualifier: "Elektrik" });
const mergeButton = "Mit \u2068„Spannung (Elektrik)“\u2069 zusammenführen";

/** The proposals 1 and 2 merged into "Spannung (Elektrik)". */
async function merged() {
  const server = serve([groupOf("Spannung", [1, 2], { confirmed: TWIN() }), groupOf("Strom", [3])]);
  const { wrapper } = await page();
  const [item] = items(wrapper);
  await press(item, item.findAll("button").find((one) => one.text().startsWith("Mit „"))?.text() ?? mergeButton);
  return { server, wrapper };
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "getConcept").mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { revision: 7 })));
});
afterEach(leavePage);

describe("a decision of this visit", () => {
  it("to turn down is taken back at the revision it left, and the proposal is open again", async () => {
    serve([groupOf("Spannung", [1, 2]), groupOf("Strom", [3])]);
    const { wrapper } = await page();
    expect(wrapper.find("#concept-decisions").exists()).toBe(false);
    await press(items(wrapper)[0], "Verwerfen");
    expect(words(decisions(wrapper))).toMatch(/Spannung\s*verworfen/);
    expect(wrapper.get("a[href='#concept-decisions']").text()).toBe(t("conceptReview.said.toDecisions"));

    await press(decisions(wrapper), "Zurücknehmen");

    expect(api.reopenProposals).toHaveBeenCalledExactlyOnceWith([
      { id: uuid(1), revision: 2 },
      { id: uuid(2), revision: 2 },
    ]);
    expect(names(wrapper)).toEqual(["Spannung", "Strom"]);
    expect(said(wrapper)).toBe("Wieder offen: „Spannung“.");
    expect(buttonNames(decisions(wrapper))).not.toContain("Zurücknehmen");
    // the button went: the keyboard to what it did
    expect(focused()).toContain("zurückgenommen");
  });

  it("to confirm or to merge leads to the page of the concept that stands now, beside this one", async () => {
    const toPage = (wrapper: VueWrapper) => decisions(wrapper).findAll("a").filter((one) => one.text().includes("Zur Seite des Konzepts"));
    const { wrapper } = await merged();
    const [target] = toPage(wrapper);
    expect(target.attributes("href")).toBe("/konzepte/k1");
    // a new tab, signed in: what was decided goes with this page
    expect(target.attributes()).toMatchObject({ target: "_blank", rel: "opener" });
    expect(target.text()).toContain("(neuer Tab)");
    expect(words(decisions(wrapper).get(`[id="${target.attributes("aria-describedby")}"]`))).toContain("Spannung (Elektrik)");

    // taken apart again, there is no one concept it led to
    vi.mocked(api.undoMerge).mockImplementation((seen) =>
      Promise.resolve({ concept: conceptRead(seen.id, "Spannung", { state: "proposed" }), keeping: [] }),
    );
    await press(decisions(wrapper), "Zurücknehmen");
    expect(toPage(wrapper)).toHaveLength(0);

    const [strom] = items(wrapper).filter((one) => one.text().includes("Strom"));
    await press(strom, "Verwerfen");
    expect(toPage(wrapper)).toHaveLength(0);
  });

  it("to confirm leads to the page of the concept confirmed", async () => {
    serve([groupOf("Strom", [3])]);
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Bestätigen");

    expect(decisions(wrapper).get("a").attributes("href")).toBe(`/konzepte/${uuid(3)}`);
  });

  it("to merge stays where the competency is there again, and says so in words of its own", async () => {
    const { wrapper } = await merged();
    vi.mocked(api.undoMerge).mockRejectedValueOnce(refused("competency_exists", { concept_id: "k8" }));

    await press(decisions(wrapper), "Zurücknehmen");

    const alert = words(decisions(wrapper).get("[role=alert]"));
    expect(alert).toContain(t("conceptReview.failed.undo"));
    expect(alert).toContain("Zusammenführung bleibt deshalb");
    // that is of a proposal to confirm
    expect(alert).not.toContain(refusalText("competency_exists"));
  });

  it("to merge is taken back, the last merged first, and tells what goes on naming the other", async () => {
    const { wrapper } = await merged();
    expect(words(decisions(wrapper))).toContain("bekommt es ihn dadurch nicht zurück");
    expect(button(decisions(wrapper), "Zurücknehmen").element.closest(".decisions__row")?.textContent).toContain("zusammengeführt mit");
    vi.mocked(api.undoMerge).mockImplementation((seen) =>
      Promise.resolve({
        concept: conceptRead(seen.id, "Spannung", { state: "proposed" }),
        keeping: [conceptOf("k5", "Spannung messen", { concept_class: "competency", state: "confirmed" })],
      }),
    );

    await press(decisions(wrapper), "Zurücknehmen");

    expect(vi.mocked(api.undoMerge).mock.calls).toEqual([[{ id: uuid(2), revision: 2 }], [{ id: uuid(1), revision: 2 }]]);
    expect(said(wrapper)).toBe("Getrennt: „Spannung“ und „Spannung (Elektrik)“ stehen wieder für sich.");
    expect(words(decisions(wrapper))).toContain("Diese bestätigten Kompetenzen gehören weiter zu „Spannung (Elektrik)“:");
    expect(decisions(wrapper).findAll("ul li").map((one) => one.text())).toEqual(["Spannung messen"]);
    // said before it was taken back, and no use after
    expect(words(decisions(wrapper))).not.toContain("Nimmst du es zurück");
  });

  it("taken back in part keeps the way back for the rest", async () => {
    const { wrapper } = await merged();
    vi.mocked(api.undoMerge)
      .mockResolvedValueOnce({ concept: conceptRead(uuid(2), "Spannung"), keeping: [] })
      .mockRejectedValueOnce(new ApiError("network", 0));
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "merged", merged_into: TWIN() })));

    await press(decisions(wrapper), "Zurücknehmen");
    expect(decisions(wrapper).get("[role=alert]").text()).toContain("Nur ein Teil wurde zurückgenommen; 1 Vorschlag steht noch aus.");
    await press(decisions(wrapper), "Zurücknehmen");

    expect(api.undoMerge).toHaveBeenLastCalledWith({ id: uuid(1), revision: 2 });
    expect(decisions(wrapper).find("[role=alert]").exists()).toBe(false);
  });

  it("whose name another took leads to that concept, to be renamed", async () => {
    const { wrapper } = await merged();
    vi.mocked(api.undoMerge).mockRejectedValueOnce(refused("name_taken", { concept_id: "k8" }));
    vi.spyOn(api, "changeConcept").mockImplementation((id, revision, fields) => Promise.resolve(conceptRead(id, "Spannung", { ...fields, revision: revision + 1 })));

    await press(decisions(wrapper), "Zurücknehmen");
    expect(decisions(wrapper).text()).toContain(refusalText("name_taken"));
    await press(decisions(wrapper), "Ansehen und ändern");
    await type(decisions(wrapper), "Zusatz", "Mechanik");
    await press(decisions(wrapper), "Speichern");

    expect(api.changeConcept).toHaveBeenCalledExactlyOnceWith("k8", 7, { qualifier: "Mechanik" });
    // and back: the rest is still to be taken back
    expect(buttonNames(decisions(wrapper))).toContain("Zurücknehmen");
  });

  it("others build upon leads to each of those, to be taken apart first", async () => {
    const { wrapper } = await merged();
    vi.mocked(api.undoMerge).mockRejectedValueOnce(refused("merge_built_upon", { concepts: ["k6"] }));
    vi.mocked(api.getConcept).mockImplementation((id) =>
      Promise.resolve(conceptRead(id, "Strom messen", { state: "merged", revision: 3, merged_into: conceptOf("k5", "Spannung messen") })),
    );

    await press(decisions(wrapper), "Zurücknehmen");
    expect(decisions(wrapper).text()).toContain(refusalText("merge_built_upon"));
    await press(decisions(wrapper), "Ansehen und ändern");
    await press(decisions(wrapper), "Wieder trennen");

    expect(api.undoMerge).toHaveBeenLastCalledWith({ id: "k6", revision: 3 });
    expect(said(wrapper)).toBe("Getrennt: „Strom messen“ und „Spannung messen“ stehen wieder für sich.");
  });

  it("changed by another since is taken back at the new revision, or not at all where it stands otherwise", async () => {
    serve([groupOf("Spannung", [1])]);
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Verwerfen");
    vi.mocked(api.reopenProposals).mockRejectedValueOnce(refused("stale_revision", { stale: [{ kind: "concept", id: uuid(1), current: 7 }] }));
    vi.mocked(api.getConcept).mockImplementationOnce((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "rejected", revision: 7 })));

    await press(decisions(wrapper), "Zurücknehmen");
    expect(decisions(wrapper).get("[role=alert]").text()).toContain(refusalText("stale_revision"));
    vi.mocked(api.reopenProposals).mockRejectedValueOnce(refused("concept_decided", { concept_id: uuid(1), state: "proposed" }));
    vi.mocked(api.getConcept).mockImplementationOnce((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "proposed", revision: 8 })));
    await press(decisions(wrapper), "Zurücknehmen");

    expect(api.reopenProposals).toHaveBeenLastCalledWith([{ id: uuid(1), revision: 7 }]);
    expect(decisions(wrapper).text()).toContain(t("conceptReview.decisions.elsewhere"));
    expect(buttonNames(decisions(wrapper))).not.toContain("Zurücknehmen");
  });

  it("that could not be looked at again keeps its way back", async () => {
    serve([groupOf("Spannung", [1])]);
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Verwerfen");
    vi.mocked(api.reopenProposals).mockRejectedValueOnce(refused("stale_revision", { stale: [{ kind: "concept", id: uuid(1), current: 7 }] }));
    vi.mocked(api.getConcept).mockRejectedValueOnce(new ApiError("network", 0));

    await press(decisions(wrapper), "Zurücknehmen");

    expect(buttonNames(decisions(wrapper))).toContain("Zurücknehmen");
  });
});

describe("a concept changed", () => {
  it("once confirmed shows its address and its former names, and sends what was changed alone", async () => {
    serve([groupOf("Spannung", [1])]);
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Bestätigen");
    vi.mocked(api.getConcept).mockImplementation((id) =>
      Promise.resolve(
        conceptRead(id, "Spannung", {
          revision: 2,
          granularity: TERM,
          definition: "Was Ladungen treibt.",
          names: [
            { label: "voltage", role: "alt", language: "en" },
            { label: "el. Spannung", role: "hidden", language: "de" },
          ],
        }),
      ),
    );
    vi.spyOn(api, "changeConcept").mockImplementation((id, revision, fields) =>
      Promise.resolve(conceptRead(id, "Spannung", { ...fields, revision: revision + 1 })),
    );

    await press(decisions(wrapper), "Ansehen und ändern");
    expect(decisions(wrapper).text()).toContain(`https://example.org/concept/${uuid(1)}`);
    const facts = decisions(wrapper).findAll("dl > div").map((one) => one.text());
    // what cannot be changed here is not shown beside what can
    expect(facts.join()).not.toMatch(/voltage|Was Ladungen treibt/);
    expect(facts).toContain("Frühere Namenel. Spannung");
    await type(decisions(wrapper), "Bezeichnung", "elektrische Spannung");
    await press(decisions(wrapper), "Speichern");

    expect(api.changeConcept).toHaveBeenCalledExactlyOnceWith(uuid(1), 2, { label: "elektrische Spannung" });
    expect(said(wrapper)).toBe("Gespeichert: „elektrische Spannung“.");
    expect(words(decisions(wrapper))).toMatch(/^.*elektrische Spannung\s*bestätigt/);
    expect(focused()).toBe("Ansehen und ändern");
  });

  it("that is one document's proposal alone stands apart afterwards, the others keep what was typed", async () => {
    const server = serve([groupOf("Spannung", [1, 2, 3])]);
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "proposed", iri: null, document_id: "d1" })));
    vi.spyOn(api, "changeConcept").mockImplementation((id, revision, fields) => {
      const apart = groupOf("Spannung", [1]);
      apart.proposals[0].qualifier = "Muskel";
      server.groups = [apart, groupOf("Spannung", [2, 3])];
      return Promise.resolve(conceptRead(id, "Spannung", { ...fields, state: "proposed", revision: revision + 1 }));
    });
    const { wrapper } = await page();
    await type(items(wrapper)[0], "Bezeichnung", "elektrische Spannung");

    await press(items(wrapper)[0], "Einzeln ändern");
    const editor = items(wrapper)[0].get("[data-test=concept-editor]");
    expect(editor.text()).toContain("nur für den Vorschlag aus diesem einen Dokument");
    await type(editor, "Zusatz", "Muskel");
    await press(editor, "Speichern");

    expect(api.changeConcept).toHaveBeenCalledExactlyOnceWith(uuid(1), 1, { qualifier: "Muskel" });
    expect(names(wrapper)).toEqual(["Spannung (Muskel)", "Spannung"]);
    expect(field(items(wrapper)[1], "Bezeichnung").element.value).toBe("elektrische Spannung");
    // the keyboard is not lost with the editor
    expect(focused()).toContain("Spannung");
  });

  it("refused for a proposal of the same name names it and keeps what was typed", async () => {
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.getConcept).mockImplementation((id) =>
      Promise.resolve(id === uuid(1) ? conceptRead(id, "Spannung", { state: "proposed" }) : conceptRead(id, "Strom", { state: "rejected" })),
    );
    vi.spyOn(api, "changeConcept").mockRejectedValue(refused("proposal_exists", { concept_id: uuid(5) }));
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Einzeln ändern");
    const editor = items(wrapper)[0].get("[data-test=concept-editor]");
    await type(editor, "Bezeichnung", "Strom");

    await press(editor, "Speichern");

    expect(editor.text()).toContain(refusalText("proposal_exists"));
    expect(words(editor)).toMatch(/Strom\s*Inhalt, verworfen/);
    expect(field(editor, "Bezeichnung").element.value).toBe("Strom");
    // one turned down is merged into by none
    expect(buttonNames(editor).filter((one) => one.startsWith("Mit"))).toEqual([]);
    await press(editor, "Zusatz eingeben");
    expect(document.activeElement).toBe(field(editor, "Zusatz").element);
  });

  it("changed by another meanwhile is read again, what was typed kept", async () => {
    serve([groupOf("Spannung", [1])]);
    let revision = 1;
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "proposed", revision: revision++ })));
    vi.spyOn(api, "changeConcept").mockRejectedValueOnce(refused("stale_revision")).mockImplementation((id, _, fields) => Promise.resolve(conceptRead(id, "Spannung", fields)));
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Einzeln ändern");
    const editor = items(wrapper)[0].get("[data-test=concept-editor]");
    await type(editor, "Zusatz", "Elektrik");

    await press(editor, "Speichern");
    expect(editor.get("[role=alert]").text()).toBe(t("conceptReview.failed.meanwhile"));
    await press(editor, "Speichern");

    expect(api.changeConcept).toHaveBeenLastCalledWith(uuid(1), 2, { qualifier: "Elektrik" });
  });

  it("that could not be read is asked for again, and unchanged is not sent", async () => {
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.getConcept).mockRejectedValueOnce(new ApiError("network", 0));
    const change = vi.spyOn(api, "changeConcept");
    const { wrapper } = await page();

    await press(items(wrapper)[0], "Einzeln ändern");
    await press(items(wrapper)[0].get("[role=alert]"), t("states.retry"));
    await press(items(wrapper)[0], "Speichern");

    expect(change).not.toHaveBeenCalled();
    expect(items(wrapper)[0].text()).toContain(t("conceptReview.editor.unchanged"));
    await press(items(wrapper)[0], "Schließen");
    expect(focused()).toBe("Einzeln ändern");
  });
});
