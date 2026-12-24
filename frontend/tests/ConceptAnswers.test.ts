// The editors' review of concepts where the answer to a decision stays away (conceptRefusals.ts, conceptDecisions.ts).
import type { VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";

import { TERM, conceptRead, groupOf, serve, uuid } from "./conceptReviewFixtures";
import { buttonNames, decisions, field, focused, items, leavePage, names, page, press, said, words } from "./conceptReviewPage";
import { conceptOf } from "./interpretationFixtures";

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

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "getConcept").mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { qualifier: "Elektrik" })));
});
afterEach(leavePage);

describe("an answer that stayed away", () => {
  it.each([
    ["the connection", lost],
    ["a 503", down],
  ])("of a confirmation that took effect is no colleague's: it is recorded (%s)", async (_what, failure) => {
    const server = serve([groupOf("Spannung", [1, 2]), groupOf("Strom", [3])]);
    vi.mocked(api.confirmProposals).mockImplementation((seen) => {
      server.take(seen);
      return Promise.reject(failure());
    });
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { revision: 2, granularity: TERM })));
    const { wrapper } = await page();

    await press(items(wrapper)[0], "Bestätigen");

    expect(names(wrapper)).toEqual(["Strom"]);
    expect(said(wrapper)).toContain("„Spannung“ ist bestätigt");
    expect(words(decisions(wrapper))).toMatch(/Spannung\s*bestätigt/);
  });

  it("of a rejection leaves its way back", async () => {
    const server = serve([groupOf("Spannung", [1, 2])]);
    vi.mocked(api.rejectProposals).mockImplementation((seen) => {
      server.take(seen);
      return Promise.reject(lost());
    });
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "rejected", revision: 2 })));
    const { wrapper } = await page();

    await press(items(wrapper)[0], "Verwerfen");
    await press(decisions(wrapper), "Zurücknehmen");

    expect(api.reopenProposals).toHaveBeenCalledExactlyOnceWith([1, 2].map((at) => ({ id: uuid(at), revision: 2 })));
  });

  it("of a rejection or its undo of many is looked up by one concept: the server takes all or none", async () => {
    const at = range(300);
    const server = serve([groupOf("Spannung", at)]);
    const { wrapper } = await page();
    vi.mocked(api.rejectProposals).mockImplementation((seen) => {
      server.take(seen);
      return Promise.reject(lost());
    });
    const read = vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "rejected", revision: 2 })));
    await press(items(wrapper)[0], "Verwerfen");
    expect(read).toHaveBeenCalledTimes(1);

    vi.mocked(api.reopenProposals).mockRejectedValue(lost());
    read.mockClear().mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "proposed", revision: 3 })));
    await press(decisions(wrapper), "Zurücknehmen");

    expect(api.reopenProposals).toHaveBeenCalledExactlyOnceWith(at.map((one) => ({ id: uuid(one), revision: 2 })));
    expect(read).toHaveBeenCalledTimes(1);
    expect(said(wrapper)).toBe("„Spannung“ ist wieder offen.");
  });

  it.each([
    ["confirming under another label", "Bestätigen"],
    ["turning down", "Verwerfen"],
  ])("is looked up before anything else is sent: %s", async (_what, next) => {
    const server = serve([groupOf("Spannung", [1]), groupOf("Strom", [2])]);
    vi.mocked(api.confirmProposals).mockImplementationOnce((seen) => {
      server.take(seen);
      return Promise.reject(lost());
    });
    vi.mocked(api.getConcept).mockRejectedValueOnce(lost());
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Bestätigen");
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { granularity: TERM, revision: 2 })));
    await field(items(wrapper)[0], "Bezeichnung").setValue("elektrische Spannung");

    await press(items(wrapper)[0], next);

    expect(api.confirmProposals).toHaveBeenCalledTimes(1);
    expect(api.rejectProposals).not.toHaveBeenCalled();
    expect(names(wrapper)).toEqual(["Strom"]);
    expect(said(wrapper)).toContain("„Spannung“ ist bestätigt");
  });

  it("still unknown holds the next decision back, and lets it go once known not to have taken effect", async () => {
    serve([groupOf("Spannung", [1], { confirmed: TWIN() })]);
    vi.mocked(api.rejectProposals).mockRejectedValue(lost());
    vi.mocked(api.getConcept).mockRejectedValue(lost());
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Verwerfen");

    await press(items(wrapper)[0], intoTwin(wrapper));
    expect(api.mergeConcept).not.toHaveBeenCalled();
    expect(items(wrapper)[0].get("[role=alert]").text()).toBe(t("conceptReview.failed.unknown"));
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "proposed" })));
    await press(items(wrapper)[0], intoTwin(wrapper));

    expect(api.mergeConcept).toHaveBeenCalledTimes(1);
    expect(said(wrapper)).toContain("zusammengeführt");
  });

  it("of a change is looked up before the next one, which goes on from it", async () => {
    serve([groupOf("Spannung", [1])]);
    let now = conceptRead(uuid(1), "Spannung", { state: "proposed" });
    let reachable = true;
    vi.mocked(api.getConcept).mockImplementation(() => (reachable ? Promise.resolve({ ...now }) : Promise.reject(lost())));
    const change = vi.spyOn(api, "changeConcept").mockImplementation((_id, revision, fields) => {
      if (revision !== now.revision) return Promise.reject(refused("stale_revision"));
      now = { ...now, ...fields, revision: revision + 1 };
      return reachable ? Promise.resolve({ ...now }) : Promise.reject(lost());
    });
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Einzeln ändern");
    const editor = items(wrapper)[0].get("[data-test=concept-editor]");
    await field(editor, "Zusatz").setValue("Elektrik");
    reachable = false;
    await press(editor, "Speichern");
    reachable = true;
    await field(editor, "Zusatz").setValue("Physik");

    await press(editor, "Speichern");

    expect(change.mock.calls.map(([, revision, fields]) => [revision, fields])).toEqual([
      [1, { qualifier: "Elektrik" }],
      [2, { qualifier: "Physik" }],
    ]);
    expect(said(wrapper)).toBe("„Spannung (Physik)“ ist gespeichert.");
  });

  it("does not make its own second try a colleague's decision", async () => {
    const server = serve([groupOf("Spannung", [1]), groupOf("Strom", [2])]);
    vi.mocked(api.rejectProposals).mockRejectedValueOnce(lost()).mockRejectedValueOnce(refused("concept_decided", { concept_id: uuid(1), state: "rejected" }));
    // it took effect only after the look
    vi.mocked(api.getConcept)
      .mockImplementationOnce((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "proposed" })))
      .mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "rejected", revision: 2 })));
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Verwerfen");
    server.take([{ id: uuid(1), revision: 1 }]);

    await press(items(wrapper)[0], "Verwerfen");

    expect(said(wrapper)).toBe("„Spannung“ ist verworfen.");
    expect(buttonNames(decisions(wrapper))).toContain("Zurücknehmen");
  });

  it("amid a merge is counted, taken back with the rest, and the merge goes on", async () => {
    const { server, wrapper } = await twinPage(3);
    vi.mocked(api.mergeConcept).mockImplementation((seen) => {
      server.take([seen]);
      return seen.id === uuid(2) ? Promise.reject(lost()) : Promise.resolve(merged(seen.id));
    });
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(merged(id)));

    await press(items(wrapper)[0], intoTwin(wrapper));
    expect(names(wrapper)).toEqual(["Strom"]);
    await press(decisions(wrapper), "Zurücknehmen");

    expect(vi.mocked(api.undoMerge).mock.calls.map(([one]) => one.id)).toEqual([3, 2, 1].map(uuid));
  });

  it("that cannot be looked up is said to be unknown, blames nobody, and can be looked up again", async () => {
    const server = serve([groupOf("Spannung", [1]), groupOf("Strom", [2])]);
    vi.mocked(api.rejectProposals).mockImplementation((seen) => {
      server.take(seen);
      return Promise.reject(lost());
    });
    vi.mocked(api.getConcept).mockRejectedValue(lost());
    const { wrapper } = await page();

    await press(items(wrapper)[0], "Verwerfen");
    const alert = items(wrapper)[0].get("[role=alert]").text();
    expect(alert).toBe(t("conceptReview.failed.unknown"));
    expect(alert).not.toMatch(/[Jj]emand/);
    await press(items(wrapper)[0], "Noch einmal nachsehen");
    expect(focused()).toBe("Noch einmal nachsehen");
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "rejected", revision: 2 })));
    await press(items(wrapper)[0], "Noch einmal nachsehen");

    expect(api.rejectProposals).toHaveBeenCalledTimes(1);
    expect(names(wrapper)).toEqual(["Strom"]);
    expect(buttonNames(decisions(wrapper))).toContain("Zurücknehmen");
  });

  it("keeps its entry until it is known, though the list is read again without it", async () => {
    const server = serve([groupOf("Spannung", [1]), groupOf("Strom", [2]), groupOf("Kraft", [3])]);
    vi.mocked(api.rejectProposals).mockImplementationOnce((seen) => {
      server.take(seen);
      return Promise.reject(lost());
    });
    vi.mocked(api.getConcept).mockRejectedValue(lost());
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Verwerfen");

    await press(items(wrapper)[1], "Verwerfen");

    expect(names(wrapper)).toEqual(["Spannung", "Kraft"]);
    expect(buttonNames(items(wrapper)[0])).toContain("Noch einmal nachsehen");
  });

  it("amid a merge leaves the entry with what is still to do, though the list cannot be read either", async () => {
    const { wrapper } = await twinPage(3);
    vi.mocked(api.mergeConcept).mockResolvedValueOnce(merged(uuid(1))).mockRejectedValueOnce(lost());
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "proposed" })));
    vi.mocked(api.listProposals).mockRejectedValue(lost());
    await press(items(wrapper)[0], intoTwin(wrapper));

    await press(items(wrapper)[0], intoTwin(wrapper));

    expect(vi.mocked(api.mergeConcept).mock.calls.map(([one]) => one.id)).toEqual([1, 2, 2, 3].map(uuid));
  });

  it("looked up again and found not done says so, the keyboard kept in the entry", async () => {
    serve([groupOf("Spannung", [1])]);
    vi.mocked(api.confirmProposals).mockRejectedValue(lost());
    vi.mocked(api.getConcept).mockRejectedValueOnce(lost());
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Bestätigen");
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "proposed" })));

    await press(items(wrapper)[0], "Noch einmal nachsehen");

    expect(items(wrapper)[0].get("[role=alert]").text()).toBe(t("conceptReview.failed.confirm"));
    expect(items(wrapper)[0].element.contains(document.activeElement)).toBe(true);
  });

  it("of a merge's step looked up again joins what is taken back", async () => {
    const { server, wrapper } = await twinPage(2);
    vi.mocked(api.mergeConcept).mockImplementation((seen) => {
      server.take([seen]);
      return seen.id === uuid(2) ? Promise.reject(lost()) : Promise.resolve(merged(seen.id));
    });
    vi.mocked(api.getConcept).mockRejectedValue(lost());
    await press(items(wrapper)[0], intoTwin(wrapper));
    expect(items(wrapper)[0].get("[role=alert]").text()).toContain("Nur 1 von 2 Vorschlägen zusammengeführt.");
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(merged(id)));

    await press(items(wrapper)[0], "Noch einmal nachsehen");
    expect(names(wrapper)).toEqual(["Strom"]);
    await press(decisions(wrapper), "Zurücknehmen");

    expect(vi.mocked(api.undoMerge).mock.calls.map(([one]) => one.id)).toEqual([2, 1].map(uuid));
  });

  it("of an undo that took effect ends it as done", async () => {
    const { wrapper } = await twinPage(1);
    await press(items(wrapper)[0], intoTwin(wrapper));
    vi.mocked(api.undoMerge).mockRejectedValue(down());
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(conceptRead(id, "Spannung", { state: "proposed", revision: 3 })));

    await press(decisions(wrapper), "Zurücknehmen");

    expect(decisions(wrapper).find("[role=alert]").exists()).toBe(false);
    expect(said(wrapper)).toContain("wieder für sich");
    expect(words(decisions(wrapper))).not.toMatch(/[Jj]emand/);
  });

  it("of a change that took effect is saved", async () => {
    serve([groupOf("Spannung", [1])]);
    let now = conceptRead(uuid(1), "Spannung", { state: "proposed" });
    vi.mocked(api.getConcept).mockImplementation(() => Promise.resolve({ ...now }));
    vi.spyOn(api, "changeConcept").mockImplementation((_id, revision, fields) => {
      now = { ...now, ...fields, revision: revision + 1 };
      return Promise.reject(lost());
    });
    const { wrapper } = await page();
    await press(items(wrapper)[0], "Einzeln ändern");
    await field(items(wrapper)[0].get("[data-test=concept-editor]"), "Zusatz").setValue("Elektrik");

    await press(items(wrapper)[0], "Speichern");

    expect(said(wrapper)).toBe("„Spannung (Elektrik)“ ist gespeichert.");
  });
});
