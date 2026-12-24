// The editors' review of concepts while a merge or its undoing runs, and where others decide meanwhile
// (conceptDecisions.ts, conceptUndo.ts, conceptRuns.ts).
import { flushPromises, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";

import { TERM, TOPIC, competencyOf, conceptRead, groupOf, proposalOf, serve, uuid } from "./conceptReviewFixtures";
import { button, buttonNames, decisions, field, focused, items, leavePage, page, press, said, words } from "./conceptReviewPage";
import { conceptOf, hitOf } from "./interpretationFixtures";
import { deferred } from "./registerEntries";

const refused = (code: string, details: Record<string, unknown> = {}) => new ApiError("server", 409, code, "English.", details);
const lost = () => new ApiError("network", 0);
const down = () => new ApiError("server", 503);
const TWIN = () => conceptOf("k1", "Spannung", { state: "confirmed", qualifier: "Elektrik" });
const merged = (id: string, into = "k1") =>
  conceptRead(id, "Spannung", { state: "merged", revision: 2, merged_into: conceptOf(into, "Spannung", { state: "confirmed" }) });
const intoTwin = (wrapper: VueWrapper) =>
  items(wrapper)[0].findAll("button").find((one) => one.text().startsWith("Mit „"))?.text() ?? "no merge";
const range = (count: number) => Array.from({ length: count }, (_, at) => at + 1);

/** An entry of `count` proposals beside its confirmed twin, and one more. */
async function twinPage(count: number) {
  const server = serve([groupOf("Spannung", range(count), { confirmed: TWIN() }), groupOf("Strom", [90])]);
  return { server, ...(await page()) };
}

/** Chooses "Spannung (Elektrik)" (k7) in the first entry's search. */
async function choose(wrapper: VueWrapper): Promise<void> {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k7", "Spannung", { qualifier: "Elektrik" })]));
  await press(items(wrapper)[0], "Mit vorhandenem zusammenführen");
  await items(wrapper)[0].get("[role=combobox]").setValue("Spann");
  await vi.advanceTimersByTimeAsync(300);
  await items(wrapper)[0].get("[role=option]").trigger("click");
  await flushPromises();
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "getConcept").mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { qualifier: "Elektrik" })));
});
afterEach(() => {
  vi.useRealTimers();
  leavePage();
});

describe("leaving while something runs", () => {
  it("asks during a merge, says how far it is, and stops it after the request under way", async () => {
    const { wrapper, router } = await twinPage(3);
    const second = deferred<api.Concept>();
    vi.mocked(api.mergeConcept).mockResolvedValueOnce(merged(uuid(1))).mockReturnValueOnce(second.promise);
    await press(items(wrapper)[0], intoTwin(wrapper));

    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    expect(unload.defaultPrevented).toBe(true);
    void router.push("/elsewhere");
    await flushPromises();
    const dialog = wrapper.get("[role=dialog]");
    expect(dialog.text()).toContain("1 von 3 Vorschlägen");
    expect(dialog.text()).not.toContain("eingegeben");
    await press(dialog, "Trotzdem gehen");
    expect(router.currentRoute.value.name).toBe("elsewhere");
    second.resolve(merged(uuid(2)));
    await flushPromises();

    expect(api.mergeConcept).toHaveBeenCalledTimes(2);
  });

  it("says that nothing runs any more, not that it is done, where it was refused meanwhile", async () => {
    const { wrapper, router } = await twinPage(2);
    const first = deferred<api.Concept>();
    vi.mocked(api.mergeConcept).mockReturnValueOnce(first.promise);
    await press(items(wrapper)[0], intoTwin(wrapper));
    void router.push("/elsewhere");
    await flushPromises();
    first.reject(refused("merge_unfit", { reason: "home" }));
    await flushPromises();

    const { textContent } = wrapper.get("[role=dialog]").element;
    expect(textContent).toContain("läuft nicht mehr");
    expect(textContent).not.toContain("fertig");
  });

  it("asks during an undo, stops that too, and names what was typed beside it", async () => {
    const { wrapper, router } = await twinPage(3);
    await press(items(wrapper)[0], intoTwin(wrapper));
    await field(items(wrapper)[0], "Zusatz").setValue("Physik");
    const first = deferred<{ concept: api.Concept; keeping: api.ConceptBrief[] }>();
    vi.mocked(api.undoMerge).mockReturnValueOnce(first.promise);
    await press(decisions(wrapper), "Zurücknehmen");

    void router.push("/elsewhere");
    await flushPromises();
    expect(wrapper.get("[role=dialog]").text()).toContain("Zurücknehmen läuft noch");
    expect(wrapper.get("[role=dialog]").text()).toContain("eingegeben");
    await press(wrapper.get("[role=dialog]"), "Trotzdem gehen");
    first.resolve({ concept: conceptRead(uuid(3), "Spannung"), keeping: [] });
    await flushPromises();

    expect(api.undoMerge).toHaveBeenCalledTimes(1);
  });
});

describe("the concept merged into, gone meanwhile", () => {
  it.each([
    ["decided on", () => refused("concept_decided", { concept_id: "k7", state: "merged" })],
    ["there no more", () => new ApiError("server", 404, "no_concept")],
  ])("is named, and the choice is open again: %s", async (_what, failure) => {
    serve([groupOf("el. Spannung", [1])]);
    const { wrapper } = await page();
    await choose(wrapper);
    vi.mocked(api.mergeConcept).mockRejectedValue(failure());
    vi.mocked(api.getConcept).mockImplementation((id) =>
      id === "k7" ? Promise.reject(new ApiError("server", 404, "no_concept")) : Promise.resolve(conceptRead(id, "el. Spannung", { state: "proposed" })),
    );

    await press(items(wrapper)[0], "Zusammenführen");

    expect(words(items(wrapper)[0].get("[role=alert]"))).toContain("Mit „Spannung (Elektrik)“ lässt sich nichts mehr zusammenführen");
    expect(document.activeElement).toBe(items(wrapper)[0].get("[role=combobox]").element);
  });
});

describe("the ways a refusal opened", () => {
  it("stay, with the keyboard on the one pressed, where the next step fails", async () => {
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.confirmProposals).mockRejectedValue(refused("concept_exists", { concept_id: "k9" }));
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Bestätigen");
    vi.mocked(api.mergeConcept).mockRejectedValue(down());
    const pressed = button(items(wrapper)[0], intoTwin(wrapper)).element;

    await press(items(wrapper)[0], intoTwin(wrapper));

    expect(document.activeElement).toBe(pressed);
    expect(items(wrapper)[0].get("[role=alert]").text()).toContain(t("conceptReview.failed.merge"));
    expect(buttonNames(items(wrapper)[0])).toContain("Zusatz eingeben");
  });

  it("stay in the editor too, with what was typed, though the concept cannot be read either", async () => {
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.getConcept).mockImplementation((id) =>
      Promise.resolve(conceptRead(id, id === uuid(1) ? "Spannung" : "Strom", { state: "proposed" })),
    );
    vi.spyOn(api, "changeConcept").mockRejectedValue(refused("proposal_exists", { concept_id: uuid(5) }));
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Einzeln ändern");
    const editor = items(wrapper)[0].get("[data-test=concept-editor]");
    await field(editor, "Bezeichnung").setValue("Strom");
    await press(editor, "Speichern");
    vi.mocked(api.mergeConcept).mockRejectedValue(lost());
    vi.mocked(api.getConcept).mockRejectedValue(lost());

    await press(editor, "Mit „\u2068Strom\u2069“ zusammenführen");

    expect(field(editor, "Bezeichnung").element.value).toBe("Strom");
    expect(focused()).toContain("zusammenführen");
    expect(buttonNames(editor)).toContain("Zusatz eingeben");
    expect(buttonNames(editor)).toContain("Noch einmal nachsehen");
  });
});

describe("a merge of many", () => {
  it("is stopped after the request under way, and tells how far it came", async () => {
    serve([groupOf("el. Spannung", [1, 2, 3])]);
    const { wrapper } = await page();
    await choose(wrapper);
    const first = deferred<api.Concept>();
    const server = vi.mocked(api.mergeConcept).mockReturnValueOnce(first.promise);
    await press(items(wrapper)[0], "Zusammenführen");

    await press(items(wrapper)[0], "Abbrechen");
    first.resolve(merged(uuid(1), "k7"));
    await flushPromises();

    expect(server).toHaveBeenCalledTimes(1);
    expect(said(wrapper)).toContain("1 von 3 Vorschlägen");
    expect(buttonNames(decisions(wrapper))).toContain("Zurücknehmen");
    expect(items(wrapper)[0].find("[role=combobox]").exists()).toBe(false);
    expect(focused()).toBe("Mit vorhandenem zusammenführen");
  });

  it("keeps its total and announces about every tenth part, undoing as merging", async () => {
    const { wrapper } = await twinPage(40);
    const heard: string[] = [];
    const shown: string[] = [];
    let part = (): Element => items(wrapper)[0].element;
    const listen = () => {
      const now = part().querySelector("[data-test=progress-said]")?.textContent ?? "";
      if (now && now !== heard[heard.length - 1]) heard.push(now);
      shown.push(part().querySelector("[data-test=progress]")?.textContent?.trim() ?? "");
    };
    vi.mocked(api.mergeConcept).mockImplementation(async (seen) => {
      await flushPromises();
      listen();
      return merged(seen.id);
    });
    await press(items(wrapper)[0], intoTwin(wrapper));
    await vi.waitFor(() => expect(api.mergeConcept).toHaveBeenCalledTimes(40));
    await vi.waitFor(() => expect(said(wrapper)).toContain("zusammengeführt"));
    expect(shown).toHaveLength(40);
    expect(shown.every((one) => one.includes("von 40"))).toBe(true);
    expect(heard.length).toBeGreaterThanOrEqual(9);
    expect(heard.length).toBeLessThanOrEqual(11);

    heard.length = shown.length = 0;
    part = () => decisions(wrapper).element;
    vi.mocked(api.undoMerge).mockImplementation(async (seen) => {
      await flushPromises();
      listen();
      return { concept: conceptRead(seen.id, "Spannung"), keeping: [] };
    });
    await press(decisions(wrapper), "Zurücknehmen");
    await vi.waitFor(() => expect(said(wrapper)).toContain("wieder für sich"));
    expect(shown.every((one) => one.includes("von 40"))).toBe(true);
    expect(heard.length).toBeGreaterThanOrEqual(9);
    expect(heard.length).toBeLessThanOrEqual(11);
  });

  it("that failed in part reads the list once", async () => {
    const { wrapper } = await twinPage(2);
    vi.mocked(api.mergeConcept).mockResolvedValueOnce(merged(uuid(1))).mockRejectedValueOnce(refused("stale_revision"));
    vi.mocked(api.listProposals).mockClear();

    await press(items(wrapper)[0], intoTwin(wrapper));

    expect(api.listProposals).toHaveBeenCalledTimes(1);
  });
});

describe("an undo others partly took over", () => {
  it("looks at where the concept was merged, not only that it was", async () => {
    const { wrapper } = await twinPage(1);
    await press(items(wrapper)[0], intoTwin(wrapper));
    vi.mocked(api.undoMerge).mockRejectedValueOnce(refused("stale_revision", { stale: [{ kind: "concept", id: uuid(1), current: 9 }] }));
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve({ ...merged(id, "k8"), revision: 9 }));

    await press(decisions(wrapper), "Zurücknehmen");

    expect(buttonNames(decisions(wrapper))).not.toContain("Zurücknehmen");
    expect(words(decisions(wrapper))).toContain(t("conceptReview.decisions.elsewhere"));
  });

  it("says how many of which were changed by others", async () => {
    const { wrapper } = await twinPage(3);
    await press(items(wrapper)[0], intoTwin(wrapper));
    vi.mocked(api.undoMerge).mockRejectedValueOnce(refused("not_merged"));
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "proposed", revision: 9 })));
    await press(decisions(wrapper), "Zurücknehmen");
    await press(decisions(wrapper), "Zurücknehmen");

    expect(words(decisions(wrapper))).toContain("1 von 3 Vorschlägen hat inzwischen jemand anderes geändert");
    expect(words(decisions(wrapper))).toContain("zurückgenommen");
  });
});

describe("an entry others added to", () => {
  it("is marked, and the first press shows what is new instead of deciding", async () => {
    const server = serve([groupOf("Spannung", [1, 2, 3, 4]), groupOf("Strom", [5])]);
    const { wrapper } = await page();
    const grown = groupOf("Spannung", [1, 2, 3, 4, 8, 9]);
    grown.proposals[1].revision = 4;
    server.groups = [grown, groupOf("Strom", [5])];
    await press(items(wrapper)[1], "Verwerfen");
    expect(items(wrapper)[0].text()).toContain("2 neue Vorschläge");
    expect(items(wrapper)[0].text()).toContain("1 geänderter Vorschlag");
    expect(items(wrapper)[0].text()).not.toContain("Lehrplan d9");

    await press(items(wrapper)[0], "Bestätigen");
    expect(api.confirmProposals).not.toHaveBeenCalled();
    expect(items(wrapper)[0].text()).toContain("Lehrplan d9");
    expect(focused()).toContain("Entschieden ist noch nichts");
    await press(items(wrapper)[0], "Bestätigen");

    expect(vi.mocked(api.confirmProposals).mock.calls[0][0]).toHaveLength(6);
  });

  it("is not marked for what the editor did", async () => {
    const { server, wrapper } = await twinPage(3);
    vi.mocked(api.mergeConcept).mockImplementation((seen) => {
      if (seen.id !== uuid(1)) return Promise.reject(refused("merge_unfit", { reason: "home" }));
      server.take([seen]);
      return Promise.resolve(merged(seen.id));
    });
    vi.mocked(api.undoMerge).mockImplementation((seen) => {
      const back = groupOf("Spannung", [1, 2, 3], { confirmed: TWIN() });
      back.proposals[0].revision = 3;
      server.groups = [back, groupOf("Strom", [90])];
      return Promise.resolve({ concept: conceptRead(seen.id, "Spannung", { state: "proposed", revision: 3 }), keeping: [] });
    });
    await press(items(wrapper)[0], intoTwin(wrapper));

    await press(decisions(wrapper), "Zurücknehmen");

    expect(items(wrapper)[0].text()).toContain("3 Vorschläge");
    expect(items(wrapper)[0].text()).not.toMatch(/neue[rn]? Vorschl|geänderte/);
  });
});

describe("proposals that differ in how fine they are", () => {
  it("show it, and confirming asks which one", async () => {
    const proposals = [proposalOf(1, "Spannung"), proposalOf(2, "Spannung", { granularity: TOPIC }), proposalOf(3, "Spannung")];
    serve([groupOf("Spannung", [1, 2, 3], { proposals })]);
    const { wrapper } = await page();
    const [item] = items(wrapper);
    expect(words(item)).toContain("Begriff (2), Thema (1)");

    await press(item, "Bestätigen");
    expect(api.confirmProposals).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(field(item, "Granularität").element);
    expect(field(item, "Granularität").attributes("aria-invalid")).toBe("true");
    await field(item, "Granularität").setValue(TERM);
    await press(item, "Bestätigen");

    expect(vi.mocked(api.confirmProposals).mock.calls[0][1].granularity).toBe(TERM);
  });
});

describe("a role lost, and names", () => {
  it("at a further page ends without a retry", async () => {
    serve(range(25).map((at) => groupOf(`Konzept ${at}`, [at])));
    const { wrapper } = await page();
    vi.mocked(api.listProposals).mockRejectedValue(new ApiError("forbidden", 403, "not_editor", "English."));

    await press(wrapper, "Weitere laden");

    expect(wrapper.text()).toContain(refusalText("not_editor"));
    expect(buttonNames(wrapper)).not.toContain(t("states.retry"));
    expect(buttonNames(wrapper)).not.toContain("Weitere laden");
    expect(focused()).toBe(t("conceptReview.list.heading"));
  });

  it("of the way to the content and of all documents hold the concept's", async () => {
    serve([competencyOf("Strom messen", 9, conceptOf(uuid(20), "Strom")), groupOf("Spannung", [1, 2, 3, 4])]);
    const { wrapper } = await page();
    const nameOf = (words: string, at: number) =>
      (button(items(wrapper)[at], words).attributes("aria-labelledby") ?? "").split(" ").map((id) => document.getElementById(id)?.textContent).join(" ");

    expect(nameOf("Alle 4 Dokumente zeigen", 0)).toContain("Spannung");
    expect(nameOf("Zum Inhalt", 1)).toContain("Strom messen");
  });
});
