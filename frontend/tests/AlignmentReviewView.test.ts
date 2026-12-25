// The page of the editors' review of alignments: what it lists, the decisions, and what stays after a refusal.
import { flushPromises, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";

import { BROAD, CLOSE, EXACT, alignmentOf, caseOf, conceptWith, entryOf, introductionOf, jobOf, leavePage, page, placeKey, proposalOf, runOf, serve } from "./alignmentFixtures";
import { button, buttonNames, field, focused, items, names, press, said, words } from "./conceptReviewPage";
import { deferred } from "./registerEntries";
import { CV } from "./treeFixtures";

const CONFIRMED = CV + "rev_confirmed";
const CONFIRM = "Bestätigen";
const REJECT = "Verwerfen";
const OTHER = "Anderen Eintrag wählen";
const CHOOSE = "Eintrag wählen";
const NONE_FITS = "Kein Eintrag passt";
const LINK = "Verknüpfen";
const UNDO = "Zurücknehmen";

const three = () => [proposalOf("1", "Strom"), proposalOf("2", "Kraft"), proposalOf("3", "Arbeit")];
const relation = (part: Parameters<typeof field>[0]) => field(part, "Beziehung") as unknown as { element: HTMLSelectElement; setValue: (value: string) => Promise<void> };
const decided = (wrapper: VueWrapper) => wrapper.get("section[aria-labelledby=alignment-decisions]");
const stale = (kind = "alignment") => new ApiError("server", 409, "stale_revision", "English.", { stale: [{ kind, id: "1", current: 2 }] });

/** Searches in the open picker and takes the first entry by keyboard. */
async function pick(wrapper: VueWrapper, asked: string): Promise<void> {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const input = wrapper.get("[role=combobox]");
  await input.setValue(asked);
  await vi.advanceTimersByTimeAsync(300);
  await flushPromises();
  await input.trigger("keydown", { key: "ArrowDown" });
  await input.trigger("keydown", { key: "Enter" });
  await flushPromises();
  vi.useRealTimers();
}

beforeEach(() => vi.restoreAllMocks());
afterEach(() => {
  vi.useRealTimers();
  leavePage();
});

describe("what Wikipedia says of an entry", () => {
  const NOT_CONCEPT = "Dieser Text erklärt den Eintrag, nicht das Konzept.";
  const cited = (part: Pick<VueWrapper, "findAll">) => part.findAll("blockquote").map((quote) => quote.text());

  it("stands open at the entry proposed, and says whose words they are as the relation chosen asks", async () => {
    serve([proposalOf("1", "Strom", { introduction: introductionOf("Strom (Erfindung)") }), proposalOf("2", "Kraft")]);
    const wrapper = await page();
    const [first, second] = items(wrapper);
    expect(cited(first)).toEqual(["Strom (Erfindung) ist ein erfundenes Wort."]);
    expect(first.text()).not.toContain(NOT_CONCEPT);
    expect(cited(second)).toEqual([]);

    await relation(first).setValue(BROAD);

    expect(first.text()).toContain(NOT_CONCEPT);
  });

  it("costs no key on the way from a row's heading to its decision", async () => {
    serve([proposalOf("1", "Strom", { introduction: introductionOf("Strom") }), proposalOf("2", "Kraft")]);
    const wrapper = await page();

    for (const row of items(wrapper)) {
      const stops = row.findAll("a, button, select, input");
      expect(stops.findIndex((stop) => stop.text() === CONFIRM)).toBe(3); // after the concept, the entry and the relation
    }
    // the last button of the row, and then the article, its authors and the licence
    const [first] = items(wrapper);
    expect(first.findAll("a, button").slice(-4).map((stop) => stop.element.tagName)).toEqual(["BUTTON", "A", "A", "A"]);
  });

  it("stands before the other entry in the way, whose own heading does not cover it", async () => {
    serve([proposalOf("1", "Strom", { introduction: introductionOf("Strom") })]);
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(
      new ApiError("server", 409, "exact_match_exists", "English.", { alignment_id: "9", concept_id: "k7" }),
    );
    const other = alignmentOf("9", "Strom (alt)", { relation: EXACT, review_status: CONFIRMED });
    vi.spyOn(api, "getConceptAlignments").mockImplementation((id) => Promise.resolve(conceptWith(id, "Strom", [other], { "9": introductionOf("Alter Strom") })));
    const wrapper = await page();
    await press(items(wrapper)[0], CONFIRM);

    expect(items(wrapper)[0].findAll("[role=alert], blockquote, h4").map((part) => part.element.tagName).slice(1)).toEqual(["P", "BLOCKQUOTE", "H4", "BLOCKQUOTE"]);
  });

  it("stands whole under an entry chosen by hand, and goes by the relation chosen there", async () => {
    serve([caseOf("1", "Strom")]);
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000009", "Strom", { introduction: introductionOf("Strom") })]));
    const wrapper = await page();
    await press(items(wrapper)[0], CHOOSE);
    await pick(wrapper, "Strom");

    expect(cited(wrapper)).toEqual(["Strom ist ein erfundenes Wort."]);
    expect(wrapper.text()).not.toContain(NOT_CONCEPT);
    await relation(items(wrapper)[0]).setValue(BROAD);
    expect(wrapper.text()).toContain(NOT_CONCEPT);
  });

  it("stands at the other entry that is in the way of a decision", async () => {
    serve([proposalOf("1", "Strom")]);
    const other = alignmentOf("9", "Strom (alt)", { relation: EXACT, review_status: CONFIRMED });
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(
      new ApiError("server", 409, "exact_match_exists", "English.", { alignment_id: "9", concept_id: "k7" }),
    );
    vi.spyOn(api, "getConceptAlignments").mockImplementation((id) => Promise.resolve(conceptWith(id, "Strom", [other], { "9": introductionOf("Alter Strom") })));
    const wrapper = await page();

    await press(items(wrapper)[0], CONFIRM);

    expect(cited(wrapper.get("[data-test=alignment-rival]"))).toEqual(["Alter Strom ist ein erfundenes Wort."]);
  });
});

describe("the page left", () => {
  const unloaded = () => {
    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    return unload.defaultPrevented;
  };
  const leave = async (wrapper: VueWrapper) => {
    void wrapper.vm.$router.push("/elsewhere");
    await flushPromises();
    return wrapper.find("[role=dialog]");
  };
  const place = (wrapper: VueWrapper) => wrapper.vm.$router.currentRoute.value.name;

  it("asks while a decision can be taken back, and no more once it is", async () => {
    serve(three());
    const wrapper = await page();
    expect(unloaded()).toBe(false);
    await press(items(wrapper)[0], CONFIRM);

    expect(unloaded()).toBe(true);
    const dialog = await leave(wrapper);
    expect(dialog.text()).toContain(t("alignments.leave.decided"));
    expect(dialog.text()).not.toContain(t("alignments.leave.chosen"));
    await press(dialog, t("conceptReview.leave.cancel"));
    expect(place(wrapper)).toBe("alignments");

    await press(decided(wrapper), UNDO);
    expect(unloaded()).toBe(false);
    await leave(wrapper);
    expect(place(wrapper)).toBe("elsewhere");
  });

  it("asks of an entry being chosen and of a relation chosen, until that is let go", async () => {
    serve(three());
    const wrapper = await page();
    await press(items(wrapper)[0], OTHER);
    let dialog = await leave(wrapper);
    expect(dialog.text()).toContain(t("alignments.leave.chosen"));
    expect(dialog.text()).not.toContain(t("alignments.leave.decided"));
    await press(dialog, t("conceptReview.leave.cancel"));
    await press(items(wrapper)[0], "Abbrechen");
    expect(unloaded()).toBe(false);

    const was = relation(items(wrapper)[0]).element.value;
    await relation(items(wrapper)[0]).setValue(EXACT);
    expect(unloaded()).toBe(true);
    await relation(items(wrapper)[0]).setValue(was);
    expect(unloaded()).toBe(false);

    await relation(items(wrapper)[0]).setValue(EXACT);
    dialog = await leave(wrapper);
    await press(dialog, t("conceptReview.leave.confirm"));
    expect(place(wrapper)).toBe("elsewhere");
  });

  it("asks while a decision is sent, also of a case closed, which nothing takes back", async () => {
    serve([caseOf("1", "Strom"), proposalOf("2", "Kraft")]);
    const wrapper = await page();
    const answer = deferred<void>();
    vi.mocked(api.closeAlignmentCase).mockImplementationOnce(() => answer.promise);
    await press(items(wrapper)[0], NONE_FITS);
    await press(wrapper.get("[role=dialog]"), t("alignments.close.confirm"));

    const dialog = await leave(wrapper);
    expect(dialog.text()).toContain(t("alignments.leave.sending"));
    answer.resolve();
    await flushPromises();
    // what was asked stays to be answered
    expect(wrapper.get("[role=dialog]").text()).toContain(t("alignments.leave.sending"));
    await press(wrapper.get("[role=dialog]"), t("conceptReview.leave.cancel"));
    expect(unloaded()).toBe(false);
  });

  it("asks while it is not known whether a decision was saved, and says so, until that is found out", async () => {
    serve(three());
    const wrapper = await page();
    await relation(items(wrapper)[0]).setValue(EXACT);
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(new ApiError("network", 0));
    const looked = vi.spyOn(api, "getConceptAlignments").mockRejectedValueOnce(new ApiError("network", 0));
    await press(items(wrapper)[0], CONFIRM);
    const was = relation(items(wrapper)[1]).element.value;

    expect(unloaded()).toBe(true);
    const dialog = await leave(wrapper);
    expect(dialog.text()).toContain(t("alignments.leave.unknown"));
    expect(dialog.text()).not.toContain(t("alignments.leave.chosen"));
    await press(dialog, t("conceptReview.leave.cancel"));
    expect(place(wrapper)).toBe("alignments");

    // rejected by another meanwhile: nothing of it is open any more
    looked.mockImplementation((id) => Promise.resolve(conceptWith(id, "Strom", [])));
    await press(items(wrapper)[0], t("conceptReview.failed.lookAgain"));
    await relation(items(wrapper)[0]).setValue(was);
    expect(unloaded()).toBe(false);
  });

  it("asks of a confirmation not known to be saved with the relation as it was", async () => {
    serve(three());
    const wrapper = await page();
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(new ApiError("network", 0));
    vi.spyOn(api, "getConceptAlignments").mockRejectedValueOnce(new ApiError("network", 0));
    await press(items(wrapper)[0], CONFIRM);

    expect(unloaded()).toBe(true);
    expect((await leave(wrapper)).text()).toContain(t("alignments.leave.unknown"));
  });
});

describe("the role gone meanwhile", () => {
  it("leaves nothing to take back, to save or to do: no question and no numbers", async () => {
    serve(three());
    const wrapper = await page();
    await press(items(wrapper)[0], CONFIRM);
    await press(items(wrapper)[1], OTHER);
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(new ApiError("server", 403, "not_editor"));
    await press(items(wrapper)[0], REJECT);
    expect(wrapper.find("[data-test=alignments-waiting]").exists()).toBe(false);

    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);

    expect(unload.defaultPrevented).toBe(false);
  });
});

describe("how much waits", () => {
  const waiting = (wrapper: VueWrapper) => wrapper.find("[data-test=alignments-waiting]");

  it("is told in words, of each kind there is", async () => {
    const gone = proposalOf("4", "Arbeit", { alignment: alignmentOf("4", "Arbeit", { review_status: CONFIRMED }), target_gone: true });
    const server = serve([proposalOf("1", "Strom"), proposalOf("2", "Kraft"), caseOf("3", "Folge"), gone]);
    const wrapper = await page();

    expect(waiting(wrapper).findAll("li").map((one) => one.text())).toEqual([
      t("alignments.list.unreviewed", { count: 2 }),
      t("alignments.list.open", { count: 1 }),
      t("alignments.list.targetGone", { count: 1 }),
    ]);
    expect(waiting(wrapper).text()).toContain("2 Vorschläge warten");

    server.items = [];
    await press(items(wrapper)[0], CONFIRM);
    expect(waiting(wrapper).exists()).toBe(false);
  });

  it("is not told where the numbers did not come", async () => {
    serve(three());
    vi.mocked(api.getAlignmentCounts).mockRejectedValue(new ApiError("network", 0));

    expect(waiting(await page()).exists()).toBe(false);
  });
});

describe("what waits for a decision", () => {
  it("names what is proposed in words, not by colour alone", async () => {
    const alignment = alignmentOf("1", "Folge (Mathematik)", { confidence: "low" });
    serve([
      proposalOf("1", "Folge", {
        alignment,
        concept: { id: "k1", revision: 3, concept_class: "content", label: "Folge", qualifier: "Mathematik", definition: "Eine erfundene Definition." },
        description: "Erfundene Beschreibung",
      }),
    ]);
    const wrapper = await page();

    const [item] = items(wrapper);
    expect(item.get("h3").text()).toContain("Folge (Mathematik)");
    expect(item.get("h3").text()).toContain("Inhalt");
    expect(item.get("h3").text()).toContain("Wikidata");
    expect(item.text()).toContain("Eine erfundene Definition.");
    expect(item.text()).toContain("Erfundene Beschreibung");
    const badge = item.findAll(".status-badge").find((one) => one.text() === "Maschinell vorgeschlagen");
    expect(badge?.find("svg").exists()).toBe(true);
    expect(item.text()).toContain("Sicherheit: niedrig");
    expect(relation(item).element.selectedOptions[0].text).toBe("nahezu gleichwertig");
    expect([...relation(item).element.options].map(({ text }) => text)).toEqual(["gleichwertig", "nahezu gleichwertig", "Ziel ist breiter"]);
  });

  it("links to the entry outside, guarded, and to no place its system is not at", async () => {
    const bad = alignmentOf("2", "<i>Kraft</i>");
    bad.target.iri = "javascript:alert(1)";
    serve([proposalOf("1", "Strom"), proposalOf("2", "Kraft", { alignment: bad })]);
    const wrapper = await page();

    const [first, second] = items(wrapper);
    expect(first.get("a[target]").attributes()).toMatchObject({
      href: "https://www.wikidata.org/entity/Q900001",
      target: "_blank",
      rel: "noopener noreferrer",
    });
    expect(first.get("a[target]").text()).toContain("neuer Tab");
    // but its concept's own page
    expect(second.findAll("a").map((link) => link.attributes("href"))).toEqual(["/konzepte/k2"]);
    expect(second.text()).toContain("<i>Kraft</i>");
    expect(second.find("i").exists()).toBe(false);
  });

  it("says of a confirmed one whose entry is gone that it is, and offers no second confirmation", async () => {
    const alignment = alignmentOf("1", "Strom (Eintrag)", { review_status: CONFIRMED });
    serve([proposalOf("1", "Strom", { alignment, target_gone: true })]);
    const wrapper = await page();

    const [item] = items(wrapper);
    expect(item.text()).toContain("Nicht mehr im Abzug");
    expect(item.text()).toContain("nahezu gleichwertig");
    expect(item.find("select").exists()).toBe(false);
    expect(buttonNames(item)).toEqual([REJECT, OTHER]);
  });

  it("notes that only one entry can be the same where two are to be", async () => {
    const same = (id: string, label: string) =>
      proposalOf(id, "Strom", {
        concept: { id: "k1", revision: 3, concept_class: "content", label: "Strom", qualifier: "", definition: null },
        alignment: alignmentOf(id, label, { relation: EXACT }),
      });
    serve([same("1", "Strom A"), same("2", "Strom B"), proposalOf("3", "Kraft", { alignment: alignmentOf("3", "Kraft A", { relation: EXACT }) })]);
    const wrapper = await page();

    const [first, second, third] = items(wrapper);
    expect(words(first)).toContain("„Strom B“");
    expect(first.text()).toContain("Nur einer kann gleichwertig sein");
    expect(words(second)).toContain("„Strom A“");
    expect(third.text()).not.toContain("Nur einer kann gleichwertig sein");
    await relation(first).setValue(CLOSE);
    expect(first.text()).not.toContain("Nur einer kann gleichwertig sein");
  });

  it("lets one entry of each system be the same", async () => {
    const same = (id: string, system: api.AlignmentSystem) =>
      proposalOf(id, "Strom", {
        concept: { id: "k1", revision: 3, concept_class: "content", label: "Strom", qualifier: "", definition: null },
        alignment: alignmentOf(id, `Strom ${id}`, { relation: EXACT, system }),
      });
    serve([same("1", "wikidata"), same("2", "gnd")]);
    const wrapper = await page();

    for (const item of items(wrapper)) expect(item.text()).not.toContain("Nur einer kann gleichwertig sein");
  });

  it("names each button and choice with its concept and system", async () => {
    serve([proposalOf("1", "Strom"), caseOf("2", "Folge")]);
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000001", "Folge (Mathematik)")]));
    const wrapper = await page();
    const named = (element: Element) =>
      (element.getAttribute("aria-labelledby") ?? "").split(" ").map((id) => document.getElementById(id)?.textContent?.trim() ?? "?").join(" ");
    const all = (part: ReturnType<typeof items>[number]) => part.findAll("button, select").map(({ element }) => named(element));

    const [first] = items(wrapper);
    expect(all(first)).toHaveLength(4);
    for (const name of all(first)) expect(name).toMatch(/^\S.* Strom\s*Inhalt.*Wikidata$/s);
    expect(all(first)[0]).toContain("Beziehung zum Eintrag");
    expect(all(first)[1]).toContain(CONFIRM);
    await press(items(wrapper)[1], CHOOSE);
    await pick(wrapper, "Folge");
    expect(all(items(wrapper)[1])).toHaveLength(4);
    for (const name of all(items(wrapper)[1])) expect(name).toMatch(/^\S.* Folge\s*Inhalt.*Wikidata$/s);
    await press(items(wrapper)[0], CONFIRM);
    expect(named(button(wrapper.get(".concept-said"), UNDO).element)).toMatch(/^Zurücknehmen\s+Strom/);
    expect(named(button(decided(wrapper), UNDO).element)).toMatch(/^Zurücknehmen\s+Strom/);
  });

  it("goes on by pages, a row that comes again shown once", async () => {
    const server = serve(Array.from({ length: 22 }, (_, at) => proposalOf(String(at + 1), `Wort ${at + 1}`)));
    const wrapper = await page();
    expect(items(wrapper)).toHaveLength(20);
    // confirmed elsewhere, its entry gone: the same alignment stands further down by now
    const alignment = alignmentOf("5", "Wort 5 (Eintrag)", { review_status: CONFIRMED, revision: 2 });
    server.items = [...server.items, proposalOf("5", "Wort 5", { alignment, target_gone: true })];

    await press(wrapper, "Weitere laden");

    expect(names(wrapper).filter((name) => name === "Wort 5")).toHaveLength(1);
    expect(items(wrapper)).toHaveLength(22);
    expect(items(wrapper)[21].text()).toContain("Nicht mehr im Abzug");
    expect(focused()).toContain("Wort 21");
    expect(buttonNames(wrapper)).not.toContain("Weitere laden");
  });
});

describe("the place of the list", () => {
  const many = (count: number) => Array.from({ length: count }, (_, at) => proposalOf(String(at + 1), `Wort ${at + 1}`));
  const ofGnd = (id: string, label: string) => proposalOf(id, label, { alignment: alignmentOf(id, `${label} (Eintrag)`, { system: "gnd" }) });
  const query = (wrapper: VueWrapper) => wrapper.vm.$router.currentRoute.value.query;
  const filter = (wrapper: VueWrapper) => field(wrapper, "Anzeigen") as unknown as { element: HTMLSelectElement; setValue: (value: string) => Promise<void> };
  const choose = async (wrapper: VueWrapper, system: string) => {
    await filter(wrapper).setValue(system);
    await flushPromises();
  };
  const hint = (wrapper: VueWrapper) => document.getElementById(filter(wrapper).element.getAttribute("aria-describedby") ?? "")?.textContent ?? "";
  const lastAsked = () => vi.mocked(api.listAlignments).mock.lastCall?.[0];

  it("begins where the address says, and offers the start", async () => {
    serve(many(23));
    const first = await page();
    await press(first, "Weitere laden");
    expect(query(first).ab).toBe(placeKey("20"));
    leavePage();

    const wrapper = await page(`/verknuepfungen?ab=${placeKey("20")}`);
    expect(names(wrapper)).toEqual(["Wort 21", "Wort 22", "Wort 23"]);
    expect(wrapper.text()).toContain("Die Liste beginnt dort, wo du zuletzt warst.");

    await press(wrapper, "Von vorn anzeigen");

    expect(names(wrapper)[0]).toBe("Wort 1");
    expect(query(wrapper).ab).toBeUndefined();
    expect(focused()).toBe(t("alignments.list.heading"));
    expect(buttonNames(wrapper)).not.toContain("Von vorn anzeigen");
  });

  it("offers the start where nothing is left from the place on", async () => {
    serve(three());
    const wrapper = await page(`/verknuepfungen?ab=${placeKey("9")}`);
    expect(wrapper.text()).toContain("Ab hier wartet nichts mehr auf dich.");
    expect(wrapper.text()).not.toContain(t("alignments.list.noneTitle"));

    await press(wrapper, "Von vorn anzeigen");

    expect(names(wrapper)).toHaveLength(3);
  });

  it("asks for the system chosen alone, and keeps it over a reload", async () => {
    serve([...many(22), ofGnd("30", "Strom"), ofGnd("31", "Kraft")]);
    const wrapper = await page();
    await press(wrapper, "Weitere laden");

    await choose(wrapper, "gnd");

    expect(lastAsked()).toEqual({ after: null, limit: 20, system: "gnd" });
    expect(names(wrapper)).toEqual(["Strom", "Kraft"]);
    expect(query(wrapper)).toEqual({ system: "gnd" });
    // what waits is told of what the list holds
    expect(wrapper.get("[data-test=alignments-waiting]").text()).toBe(t("alignments.list.unreviewed", { count: 2 }));

    const address = wrapper.vm.$router.currentRoute.value.fullPath;
    leavePage();
    const again = await page(address);
    expect(filter(again).element.value).toBe("gnd");
    expect(names(again)).toEqual(["Strom", "Kraft"]);

    await choose(again, "");
    expect(query(again)).toEqual({});
    expect(names(again)).toHaveLength(20);
  });

  it("goes on within the system chosen", async () => {
    serve([...many(3), ...Array.from({ length: 22 }, (_, at) => ofGnd(String(at + 4), `Gabe ${at + 1}`))]);
    const wrapper = await page("/verknuepfungen?system=gnd");

    await press(wrapper, "Weitere laden");

    expect(names(wrapper)).toHaveLength(22);
    expect(query(wrapper)).toEqual({ system: "gnd", ab: placeKey("23", "gnd") });
  });

  it.each([
    ["a key that is none", "ab=nichts", null],
    ["a system no concept is linked with", "system=kldb", null],
    ["a place in the list of another system", `ab=${placeKey("2", "gnd")}&system=wikidata`, "wikidata"],
  ])("takes for none %s", async (_what, asked, system) => {
    serve(three());
    const wrapper = await page(`/verknuepfungen?${asked}`);

    expect(lastAsked()).toEqual({ after: null, limit: 20, system });
    expect(names(wrapper)).toHaveLength(3);
    expect(wrapper.text()).not.toContain("wo du zuletzt warst");
  });

  it("says that nothing waits in the system chosen, not that nothing waits", async () => {
    serve(three());
    const wrapper = await page("/verknuepfungen?system=gnd");

    expect(wrapper.text()).toContain("Für GND wartet zurzeit nichts.");
    expect(wrapper.text()).not.toContain(t("alignments.list.noneBody"));
  });

  it("shows no row of the system before where the one chosen did not come", async () => {
    serve([...three(), ofGnd("4", "Folge")]);
    const wrapper = await page();
    vi.mocked(api.listAlignments).mockRejectedValueOnce(new ApiError("network", 0));

    await choose(wrapper, "gnd");
    expect(items(wrapper)).toHaveLength(0);
    expect(wrapper.text()).toContain(t("alignments.list.loadFailed"));

    await press(wrapper, t("states.retry"));
    expect(names(wrapper)).toEqual(["Folge"]);
  });

  it("drops a further page asked for before the system was chosen", async () => {
    serve([...many(22), ofGnd("30", "Strom")]);
    const wrapper = await page();
    const late = await api.listAlignments({ after: placeKey("20"), limit: 20, system: null });
    const answer = deferred<api.AlignmentReviewPage>();
    vi.mocked(api.listAlignments).mockReturnValueOnce(answer.promise);
    await press(wrapper, "Weitere laden");
    await choose(wrapper, "gnd");

    answer.resolve(late);
    await flushPromises();

    expect(names(wrapper)).toEqual(["Strom"]);
    expect(query(wrapper)).toEqual({ system: "gnd" });
    // read once: the page that came late moved no place, which would begin the list again
    expect(vi.mocked(api.listAlignments).mock.calls.filter(([asked]) => asked.system === "gnd")).toHaveLength(1);
  });

  it("keeps the filter shut while something chosen is not saved, and says why", async () => {
    serve(three());
    const wrapper = await page();
    expect(filter(wrapper).element.disabled).toBe(false);
    await press(items(wrapper)[0], OTHER);

    expect(filter(wrapper).element.disabled).toBe(true);
    expect(hint(wrapper)).toContain("Deine Auswahl ist noch nicht gespeichert.");

    await press(items(wrapper)[0], "Abbrechen");
    expect(filter(wrapper).element.disabled).toBe(false);
    expect(hint(wrapper)).not.toContain("nicht gespeichert");
  });

  it("keeps the filter shut while a decision is sent, and while it is not known whether it was saved", async () => {
    serve(three());
    const wrapper = await page();
    const answer = deferred<api.AtRevision>();
    vi.mocked(api.reviewAlignment).mockReturnValueOnce(answer.promise);
    vi.spyOn(api, "getConceptAlignments").mockRejectedValue(new ApiError("network", 0));
    await press(items(wrapper)[0], CONFIRM);
    expect(filter(wrapper).element.disabled).toBe(true);
    expect(hint(wrapper)).toContain("wird gerade gespeichert");

    answer.reject(new ApiError("network", 0));
    await flushPromises();

    expect(filter(wrapper).element.disabled).toBe(true);
    expect(hint(wrapper)).toContain("nicht bekannt, ob sie gespeichert wurde");
  });

  it("changes without a question where a decision can still be taken back, which stays", async () => {
    serve([...three(), ofGnd("4", "Folge")]);
    const wrapper = await page();
    await press(items(wrapper)[0], CONFIRM);

    await choose(wrapper, "gnd");

    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(query(wrapper)).toEqual({ system: "gnd" });
    expect(names(wrapper)).toEqual(["Folge"]);
    expect(buttonNames(decided(wrapper))).toContain(UNDO);
  });

  it("is the start of all systems where a link to the page names none", async () => {
    serve([...many(22), ofGnd("30", "Strom")]);
    const wrapper = await page(`/verknuepfungen?system=wikidata&ab=${placeKey("20")}`);
    expect(names(wrapper)).toHaveLength(2);

    await wrapper.vm.$router.push("/verknuepfungen");
    await flushPromises();

    expect(lastAsked()).toEqual({ after: null, limit: 20, system: null });
    expect(filter(wrapper).element.value).toBe("");
    expect(query(wrapper)).toEqual({});
  });

  it("keeps a system and what is chosen in it where a link to the page names none, and the address with them", async () => {
    serve([...many(22), ofGnd("30", "Strom")]);
    const wrapper = await page("/verknuepfungen?system=wikidata");
    await relation(items(wrapper)[0]).setValue(EXACT);

    await wrapper.vm.$router.push("/verknuepfungen");
    await flushPromises();

    expect(query(wrapper)).toEqual({ system: "wikidata" });
    expect(relation(items(wrapper)[0]).element.value).toBe(EXACT);
  });

  it("goes to the start without losing what is chosen further on", async () => {
    serve(many(45));
    const wrapper = await page(`/verknuepfungen?ab=${placeKey("20")}`);
    await relation(items(wrapper)[19]).setValue(EXACT);
    expect(names(wrapper)[19]).toBe("Wort 40");

    await press(wrapper, "Von vorn anzeigen");

    expect(names(wrapper)[0]).toBe("Wort 1");
    expect(relation(items(wrapper)[39]).element.value).toBe(EXACT);
  });

  describe("read again while something in it is chosen", () => {
    /** 20 rows shown of 25, the last one's relation chosen; a run is under way that will put 20 proposals before them. */
    async function chosenLast(shown = 25) {
      vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
      const rows = many(120 + shown).slice(120);
      const server = serve(rows, runOf({ job: jobOf() }));
      const wrapper = await page();
      const last = () => items(wrapper).find((item) => item.text().includes("Wort 140 (Eintrag)"));
      const was = relation(items(wrapper)[19]).element.value;
      await relation(items(wrapper)[19]).setValue(EXACT);
      /** The run ends; how many readings of the list that took. */
      const runEnds = async (now: api.AlignmentReviewItem[]) => {
        const before = vi.mocked(api.listAlignments).mock.calls.length;
        server.items = now;
        server.run = runOf({ job: jobOf({ status: "done", finished_at: "2026-12-24T09:10:00Z" }) });
        await vi.advanceTimersByTimeAsync(1000);
        await flushPromises();
        return vi.mocked(api.listAlignments).mock.calls.length - before;
      };
      return { rows, wrapper, last, was, runEnds };
    }

    it("keeps the choice where the start did not come and is asked for again", async () => {
      serve(many(45));
      const wrapper = await page(`/verknuepfungen?ab=${placeKey("20")}`);
      await relation(items(wrapper)[19]).setValue(EXACT);
      vi.mocked(api.listAlignments).mockRejectedValueOnce(new ApiError("network", 0));
      await press(wrapper, "Von vorn anzeigen");

      await press(wrapper, t("states.retry"));

      expect(names(wrapper)[0]).toBe("Wort 1");
      expect(relation(items(wrapper)[39]).element.value).toBe(EXACT);
      expect(filter(wrapper).element.disabled).toBe(true);
    });

    it("keeps the choice where a decision overtakes the reading from the start", async () => {
      serve(many(45));
      const wrapper = await page(`/verknuepfungen?ab=${placeKey("20")}`);
      await relation(items(wrapper)[19]).setValue(EXACT);
      const early = await api.listAlignments({ after: null, limit: 20, system: null });
      const answer = deferred<api.AlignmentReviewPage>();
      vi.mocked(api.listAlignments).mockReturnValueOnce(answer.promise);
      await press(wrapper, "Von vorn anzeigen");
      await press(items(wrapper)[0], CONFIRM);
      vi.mocked(api.listAlignments).mockClear();

      answer.resolve(early);
      await flushPromises();

      expect(names(wrapper)[0]).toBe("Wort 1");
      expect(names(wrapper)[38]).toBe("Wort 40");
      expect(relation(items(wrapper)[38]).element.value).toBe(EXACT);
      // two pages, as far as was shown; the reading overtaken asked for no more
      expect(api.listAlignments).toHaveBeenCalledTimes(2);
    });

    it("keeps the choice where a run put proposals before it, and reads no further than was shown", async () => {
      const { rows, wrapper, last, runEnds } = await chosenLast();

      expect(await runEnds([...many(20), ...rows])).toBe(2);

      expect(items(wrapper)).toHaveLength(40);
      expect(relation(last()!).element.value).toBe(EXACT);
    });

    it("keeps the choice where all there was had been shown", async () => {
      const { rows, last, runEnds } = await chosenLast(20);

      await runEnds([...many(20), ...rows]);

      expect(relation(last()!).element.value).toBe(EXACT);
    });

    it("reads a page alone once the choice is let go", async () => {
      const { rows, wrapper, was, runEnds } = await chosenLast(20);
      await relation(items(wrapper)[19]).setValue(was);

      expect(await runEnds([...many(60), ...rows])).toBe(1);
    });

    it("comes to an end where the row chosen in is gone, and is not bound by it any more", async () => {
      const { rows, wrapper, last, runEnds } = await chosenLast();

      expect(await runEnds([...many(20), ...rows.filter(({ concept }) => concept.label !== "Wort 140")])).toBe(2);
      expect(last()).toBeUndefined();
      expect(filter(wrapper).element.disabled).toBe(false);
    });
  });

  it("says still that it begins further on where the start did not come", async () => {
    serve(many(23));
    const wrapper = await page(`/verknuepfungen?ab=${placeKey("20")}`);
    vi.mocked(api.listAlignments).mockRejectedValueOnce(new ApiError("network", 0));

    await press(wrapper, "Von vorn anzeigen");

    expect(names(wrapper)[0]).toBe("Wort 21");
    expect(wrapper.text()).toContain("Die Liste beginnt dort, wo du zuletzt warst.");
    expect(buttonNames(wrapper)).toContain("Von vorn anzeigen");
  });

  it("is said once another system is chosen: the rows shown", async () => {
    serve([...three(), ofGnd("4", "Folge")]);
    const wrapper = await page();
    const status = wrapper.get("[data-test=filter-status]");
    expect(status.attributes("role")).toBe("status");
    expect(status.text()).toBe("");

    await choose(wrapper, "gnd");
    expect(status.text()).toBe("Liste für GND: 1 Zeile angezeigt.");
    await choose(wrapper, "");
    expect(status.text()).toBe("Liste für alle Normdaten: 4 Zeilen angezeigt.");
  });

  it("is said once another system is chosen: that nothing waits there", async () => {
    serve(three());
    const wrapper = await page();

    await choose(wrapper, "esco");

    expect(wrapper.get("[data-test=filter-status]").text()).toBe("Liste für ESCO: Zurzeit wartet nichts.");
    // one that did not come is told at the list, not the outcome before once more
    vi.mocked(api.listAlignments).mockRejectedValueOnce(new ApiError("network", 0));
    await choose(wrapper, "gnd");
    expect(wrapper.get("[data-test=filter-status]").text()).toBe("");
  });

  it.each([
    ["the first one's answer came late", (answer: ReturnType<typeof deferred<api.AlignmentReviewPage>>, late: api.AlignmentReviewPage) => answer.resolve(late)],
    ["the first one failed late", (answer: ReturnType<typeof deferred<api.AlignmentReviewPage>>) => answer.reject(new ApiError("network", 0))],
  ])("is said of the system chosen last where %s", async (_what, settle) => {
    serve([...three(), ofGnd("4", "Folge")]);
    const wrapper = await page();
    const late = await api.listAlignments({ after: null, limit: 20, system: "gnd" });
    const answer = deferred<api.AlignmentReviewPage>();
    vi.mocked(api.listAlignments).mockReturnValueOnce(answer.promise);
    await choose(wrapper, "gnd");
    await choose(wrapper, "esco");

    settle(answer, late);
    await flushPromises();

    expect(wrapper.get("[data-test=filter-status]").text()).toBe("Liste für ESCO: Zurzeit wartet nichts.");
    expect(query(wrapper)).toEqual({ system: "esco" });
  });

  it("is said of the system chosen last where two were chosen at once", async () => {
    serve([...three(), ofGnd("4", "Folge")]);
    const wrapper = await page();

    void filter(wrapper).setValue("esco");
    void filter(wrapper).setValue("gnd");
    await flushPromises();

    expect(wrapper.get("[data-test=filter-status]").text()).toBe("Liste für GND: 1 Zeile angezeigt.");
    expect(names(wrapper)).toEqual(["Folge"]);
  });

  it("asks for the system chosen though the answer for the one before is outstanding, and goes on in it", async () => {
    serve([...many(22), ...Array.from({ length: 21 }, (_, at) => ofGnd(String(at + 30), `Gabe ${at + 1}`))]);
    const wrapper = await page();
    vi.mocked(api.listAlignments).mockReturnValueOnce(new Promise(() => {}));
    await press(wrapper, "Weitere laden");

    await choose(wrapper, "gnd");
    expect(names(wrapper)[0]).toBe("Gabe 1");
    await press(wrapper, "Weitere laden");

    expect(names(wrapper)).toHaveLength(21);
  });

  it("does not take a further page for come where one of the system before did", async () => {
    serve([...many(22), ...Array.from({ length: 21 }, (_, at) => ofGnd(String(at + 30), `Gabe ${at + 1}`))]);
    const wrapper = await page();
    const late = await api.listAlignments({ after: placeKey("20"), limit: 20, system: null });
    const answer = deferred<api.AlignmentReviewPage>();
    vi.mocked(api.listAlignments).mockReturnValueOnce(answer.promise);
    await press(wrapper, "Weitere laden");
    await choose(wrapper, "gnd");
    vi.mocked(api.listAlignments).mockReturnValueOnce(new Promise(() => {}));
    await press(wrapper, "Weitere laden");

    answer.resolve(late);
    await flushPromises();

    expect(button(wrapper, "Weitere laden").attributes("aria-disabled")).toBe("true");
    expect(names(wrapper)).toHaveLength(20);
  });

  it("takes the keyboard to its heading where the role went as another system was chosen", async () => {
    serve(three());
    const wrapper = await page();
    vi.mocked(api.listAlignments).mockRejectedValueOnce(new ApiError("server", 403, "not_editor"));
    filter(wrapper).element.focus();

    await choose(wrapper, "gnd");

    expect(wrapper.findAll("select")).toHaveLength(0);
    expect(focused()).toBe(t("alignments.list.heading"));
  });

  describe("and the way through the browser's history", () => {
    const KEPT = { system: "wikidata", ab: placeKey("20") };
    /** Begun at a place in a system, then gone to the start of all by the navigation's link. */
    async function linked() {
      serve([...many(22), ofGnd("30", "Strom")]);
      const wrapper = await page(`/verknuepfungen?system=wikidata&ab=${KEPT.ab}`);
      await wrapper.vm.$router.push("/verknuepfungen");
      await flushPromises();
      expect(names(wrapper)[0]).toBe("Wort 1");
      const go = async (way: "back" | "forward") => {
        vi.mocked(api.listAlignments).mockClear();
        wrapper.vm.$router[way]();
        await flushPromises();
      };
      return { wrapper, go };
    }

    it("back: begins again at the place and in the system the address names, read once", async () => {
      const { wrapper, go } = await linked();

      await go("back");

      expect(names(wrapper)).toEqual(["Wort 21", "Wort 22"]);
      expect(query(wrapper)).toEqual(KEPT);
      expect(filter(wrapper).element.value).toBe("wikidata");
      expect(api.listAlignments).toHaveBeenCalledTimes(1);
    });

    it("back within one system: begins at the place, read once", async () => {
      serve(many(22));
      const wrapper = await page(`/verknuepfungen?ab=${KEPT.ab}`);
      await wrapper.vm.$router.push("/verknuepfungen");
      await flushPromises();
      vi.mocked(api.listAlignments).mockClear();

      wrapper.vm.$router.back();
      await flushPromises();

      expect(names(wrapper)).toEqual(["Wort 21", "Wort 22"]);
      expect(query(wrapper)).toEqual({ ab: KEPT.ab });
      expect(api.listAlignments).toHaveBeenCalledTimes(1);
    });

    it("forward: is at the start of all systems again, read once", async () => {
      const { wrapper, go } = await linked();
      await go("back");

      await go("forward");

      expect(names(wrapper)[0]).toBe("Wort 1");
      expect(query(wrapper)).toEqual({});
      expect(api.listAlignments).toHaveBeenCalledTimes(1);
    });

    it("the page's own change of the address begins nothing", async () => {
      serve([...many(45), ofGnd("60", "Strom")]);
      const wrapper = await page();
      vi.mocked(api.listAlignments).mockClear();

      await press(wrapper, "Weitere laden");
      await press(wrapper, "Weitere laden");
      expect(query(wrapper)).toEqual({ ab: placeKey("40") });
      expect(names(wrapper)[0]).toBe("Wort 1");
      expect(api.listAlignments).toHaveBeenCalledTimes(2);

      await choose(wrapper, "gnd");
      expect(query(wrapper)).toEqual({ system: "gnd" });
      expect(api.listAlignments).toHaveBeenCalledTimes(3);
    });

    it("back stays where something is chosen, and the address with it", async () => {
      const { wrapper, go } = await linked();
      await relation(items(wrapper)[0]).setValue(EXACT);

      await go("back");

      expect(relation(items(wrapper)[0]).element.value).toBe(EXACT);
      expect(query(wrapper)).toEqual({});
    });
  });

  it("offers neither filter nor start once the role is gone", async () => {
    serve(many(23));
    const wrapper = await page(`/verknuepfungen?ab=${placeKey("20")}`);
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(new ApiError("server", 403, "not_editor"));
    await press(items(wrapper)[0], REJECT);

    expect(wrapper.findAll("select")).toHaveLength(0);
    expect(buttonNames(wrapper)).not.toContain("Von vorn anzeigen");
  });
});

describe("the list's states", () => {
  it("waits, and says why there is nothing to decide", async () => {
    serve([]);
    const answer = deferred<api.AlignmentReviewPage>();
    vi.mocked(api.listAlignments).mockReturnValueOnce(answer.promise);
    const wrapper = await page();
    expect(wrapper.text()).toContain(t("alignments.list.loading"));

    answer.resolve({ items: [], next: null, relations: [], labels: {} });
    await flushPromises();
    expect(wrapper.get(".empty").text()).toContain("Nichts zu entscheiden");
  });

  it("says that it did not come, and tries again with the keyboard at its heading", async () => {
    serve(three());
    vi.mocked(api.listAlignments).mockRejectedValueOnce(new ApiError("server", 503, "service_unavailable"));
    const wrapper = await page();
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("service_unavailable"));

    await press(wrapper, t("states.retry"));

    expect(names(wrapper)).toEqual(["Strom", "Kraft", "Arbeit"]);
    expect(document.activeElement?.id).toBe("alignment-list");
  });

  it("is only a sentence for an account that is no editor's", async () => {
    const refused = new ApiError("forbidden", 403, "not_editor");
    serve([]);
    vi.mocked(api.listAlignments).mockRejectedValue(refused);
    vi.mocked(api.getAlignmentRun).mockRejectedValue(refused);
    vi.mocked(api.getAlignmentCounts).mockRejectedValue(refused);
    const wrapper = await page();

    expect(wrapper.findAll("[role=alert]").map((one) => one.text())).toEqual([expect.stringContaining(refusalText("not_editor") ?? "?")]);
    expect(buttonNames(wrapper)).toEqual([]);
  });

  it("is read only once the role is gone: what is shown stays, without a button", async () => {
    serve(three());
    const wrapper = await page();
    vi.mocked(api.reviewAlignment).mockRejectedValue(new ApiError("forbidden", 403, "not_editor"));

    await press(items(wrapper)[0], CONFIRM);

    expect(names(wrapper)).toEqual(["Strom", "Kraft", "Arbeit"]);
    expect(items(wrapper).flatMap(buttonNames)).toEqual([]);
    expect(wrapper.findAll("select")).toHaveLength(0);
    expect(items(wrapper)[0].text()).toContain("nahezu gleichwertig");
    expect(wrapper.text()).toContain(refusalText("not_editor"));
    expect(document.activeElement).not.toBe(document.body);
  });

  it("names its sources, the sentence ESCO asks for word for word and in German", async () => {
    serve([]);
    const wrapper = await page();

    const footer = wrapper.get("[data-test=alignment-sources]");
    expect(footer.get("[lang=en]").text()).toBe("This service uses the ESCO classification of the European Commission.");
    expect(footer.text()).toContain("Europäischen Kommission");
    expect(footer.text()).toContain("Deutschen Nationalbibliothek");
    expect(footer.text()).toContain("Wikidata");
  });
});

describe("a decision", () => {
  it("confirms at the revisions shown, with the relation chosen", async () => {
    serve(three());
    const wrapper = await page();
    await relation(items(wrapper)[0]).setValue(BROAD);

    await press(items(wrapper)[0], CONFIRM);

    expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([
      ["1", { status: "confirmed", revision: 1, concept: { id: "k1", revision: 3 }, relation: BROAD }],
    ]);
  });

  it("names no relation it left as it is, so that the proposal stays the machine's", async () => {
    serve(three());
    const wrapper = await page();

    await press(items(wrapper)[0], CONFIRM);

    expect(vi.mocked(api.reviewAlignment).mock.calls[0][1]).toEqual({ status: "confirmed", revision: 1, concept: { id: "k1", revision: 3 } });
  });

  it("moves the focus to the next item after a decision", async () => {
    serve(three());
    const wrapper = await page();

    await press(items(wrapper)[0], CONFIRM);
    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
    expect(focused()).toContain("Kraft");
    expect(said(wrapper)).toBe("Verknüpft: „Strom“ mit „Strom (Eintrag)“.");

    await press(items(wrapper)[1], REJECT);
    // the last one gone, the list's heading
    expect(document.activeElement?.id).toBe("alignment-list");
    expect(said(wrapper)).toContain("Verworfen");
    expect(api.getAlignmentCounts).toHaveBeenCalledTimes(3);
  });

  it("takes a decision back", async () => {
    serve(three());
    const wrapper = await page();
    await press(items(wrapper)[0], REJECT);

    // beside what says it, at the page's end
    await press(wrapper.get(".concept-said"), UNDO);

    expect(vi.mocked(api.reviewAlignment).mock.calls[1]).toEqual(["1", { status: "proposed", revision: 2 }]);
    expect(names(wrapper)).toContain("Strom");
    expect(focused()).toContain("Strom");
    expect(said(wrapper)).toContain("zurückgenommen");
    expect(buttonNames(wrapper.get(".concept-said"))).toEqual([]);
    expect(decided(wrapper).text()).toContain("zurückgenommen");
    expect(buttonNames(decided(wrapper))).toEqual([]);
  });

  it("takes back an earlier one from the list of decisions, and says where another changed it since", async () => {
    serve(three());
    const wrapper = await page();
    await press(items(wrapper)[0], REJECT);
    await press(items(wrapper)[0], CONFIRM);
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(stale());

    const [, first] = decided(wrapper).findAll("ol > li");
    expect(first.text()).toContain("Strom");
    await press(first, UNDO);

    expect(first.text()).toContain("nicht zurückgenommen, inzwischen anderswo geändert");
    expect(said(wrapper)).toBe("Nicht zurückgenommen: „Strom“ mit „Strom (Eintrag)“. Das wurde inzwischen anderswo geändert.");
    expect(buttonNames(first)).toEqual([]);
    expect(first.element.contains(document.activeElement)).toBe(true);
    // the later one can still be taken back
    expect(buttonNames(decided(wrapper))).toEqual([UNDO]);
  });

  it("is taken back once, however often that is pressed", async () => {
    serve(three());
    const wrapper = await page();
    await press(items(wrapper)[0], REJECT);
    vi.mocked(api.reviewAlignment).mockReturnValue(new Promise(() => undefined));

    await press(wrapper.get(".concept-said"), UNDO);
    await press(wrapper.get(".concept-said"), UNDO);
    await press(decided(wrapper), UNDO);

    expect(api.reviewAlignment).toHaveBeenCalledTimes(2);
  });

  it("not taken back leads from the line at the page's end to where that is told", async () => {
    serve(three());
    const wrapper = await page();
    await press(items(wrapper)[0], REJECT);
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(new ApiError("server", 429, "rate_limited"));

    await press(wrapper.get(".concept-said"), UNDO);

    const entry = decided(wrapper).get("ol > li");
    expect(entry.get("[role=alert]").text()).toContain(t("alignments.failed.undo"));
    expect(entry.element.contains(document.activeElement)).toBe(true);
  });

  it("gives a confirmation taken away by a rejection back as one", async () => {
    const alignment = alignmentOf("1", "Strom (Eintrag)", { review_status: CONFIRMED, revision: 4 });
    serve([proposalOf("1", "Strom", { alignment, target_gone: true })]);
    const wrapper = await page();
    await press(items(wrapper)[0], REJECT);

    await press(wrapper.get(".concept-said"), UNDO);

    expect(vi.mocked(api.reviewAlignment).mock.calls[1]).toEqual(["1", { status: "confirmed", revision: 5, concept: { id: "k1", revision: 3 } }]);
  });

  it("is sent once, however often it is pressed", async () => {
    serve(three());
    const wrapper = await page();
    vi.mocked(api.reviewAlignment).mockReturnValue(new Promise(() => undefined));

    await press(items(wrapper)[0], CONFIRM);
    await press(items(wrapper)[0], CONFIRM);
    await press(items(wrapper)[0], REJECT);

    expect(api.reviewAlignment).toHaveBeenCalledTimes(1);
    expect(button(items(wrapper)[0], CONFIRM).attributes("aria-disabled")).toBe("true");
  });

  it("does not come back with a reading asked for before it", async () => {
    serve(three());
    const wrapper = await page();
    const late = deferred<api.AlignmentReviewPage>();
    vi.mocked(api.listAlignments).mockReturnValueOnce(late.promise);
    await press(items(wrapper)[0], CONFIRM); // its reading waits
    await press(items(wrapper)[0], CONFIRM);
    late.resolve({ items: three().slice(1), next: null, relations: [CLOSE], labels: {} });
    await flushPromises();

    expect(names(wrapper)).toEqual(["Arbeit"]);
  });
});

describe("a refusal", () => {
  it("keeps what was chosen after a refusal", async () => {
    const server = serve(three());
    const wrapper = await page();
    await relation(items(wrapper)[0]).setValue(BROAD);
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(stale("concept"));
    server.items = [proposalOf("1", "Strom", { concept: { ...server.items[0].concept, revision: 4, label: "Stromstärke" } }), ...server.items.slice(1)];

    await press(items(wrapper)[0], CONFIRM);

    const [item] = items(wrapper);
    expect(item.get("[role=alert]").text()).toContain("Jemand hat das inzwischen geändert");
    expect(item.get("h3").text()).toContain("Stromstärke");
    expect(relation(item).element.value).toBe(BROAD);
    expect(document.activeElement).toBe(button(item, CONFIRM).element);
    await press(item, CONFIRM);
    expect(vi.mocked(api.reviewAlignment).mock.calls[1][1]).toMatchObject({ concept: { id: "k1", revision: 4 }, relation: BROAD });
  });

  it("says where another decided meanwhile, and goes on at the next", async () => {
    const server = serve(three());
    const wrapper = await page();
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(stale());
    server.items = server.items.slice(1);

    await press(items(wrapper)[0], CONFIRM);

    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
    expect(said(wrapper)).toContain("Nicht mehr so in der Liste: „Strom“");
    expect(focused()).toContain("Kraft");
  });

  it("for another exact match leads to that one, which can be rejected there", async () => {
    serve(three());
    const wrapper = await page();
    await relation(items(wrapper)[0]).setValue(EXACT);
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(
      new ApiError("server", 409, "exact_match_exists", "English.", { alignment_id: "9", concept_id: "k7" }),
    );
    const other = alignmentOf("9", "Strom (alt)", { relation: EXACT, review_status: CONFIRMED, revision: 6 });
    vi.spyOn(api, "getConceptAlignments").mockImplementation((id) => Promise.resolve(conceptWith(id, "Strom", [structuredClone(other), alignmentOf("8", "anderer")])));

    await press(items(wrapper)[0], CONFIRM);

    const [item] = items(wrapper);
    expect(api.getConceptAlignments).toHaveBeenCalledWith("k7");
    expect(item.get("[role=alert]").text()).toContain(refusalText("exact_match_exists"));
    const way = item.get("[data-test=alignment-rival]");
    expect(way.text()).toContain("Strom (alt)");
    expect(way.text()).not.toContain("anderer");

    await press(way, "Diese Verknüpfung verwerfen");
    expect(vi.mocked(api.reviewAlignment).mock.calls[1]).toEqual(["9", { status: "rejected", revision: 6 }]);
    expect(items(wrapper)[0].find("[data-test=alignment-rival]").exists()).toBe(false);
    expect(items(wrapper)[0].find("[role=alert]").exists()).toBe(false);
    expect(relation(items(wrapper)[0]).element.value).toBe(EXACT);
    expect(document.activeElement).toBe(button(items(wrapper)[0], CONFIRM).element);
    await press(items(wrapper)[0], CONFIRM);
    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
  });

  it("takes the rejection of another's exact match back at the concept shown, which it was merged into", async () => {
    serve(three());
    const wrapper = await page();
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(
      new ApiError("server", 409, "exact_match_exists", "English.", { alignment_id: "9", concept_id: "k7" }),
    );
    const other = alignmentOf("9", "Strom (alt)", { relation: EXACT, review_status: CONFIRMED, revision: 6 });
    vi.spyOn(api, "getConceptAlignments").mockImplementation((id) => Promise.resolve(conceptWith(id, "Strom", [structuredClone(other)])));
    await press(items(wrapper)[0], CONFIRM);
    await press(items(wrapper)[0].get("[data-test=alignment-rival]"), "Diese Verknüpfung verwerfen");

    await press(wrapper.get(".concept-said"), UNDO);

    expect(vi.mocked(api.reviewAlignment).mock.calls[2]).toEqual(["9", { status: "confirmed", revision: 7, concept: { id: "k1", revision: 3 } }]);
  });

  it("notes two exact matches a merge brought together", async () => {
    serve(three());
    const wrapper = await page();
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(
      new ApiError("server", 409, "exact_match_exists", "English.", { alignment_id: "9", concept_id: "k1" }),
    );
    const same = (id: string, label: string) => alignmentOf(id, label, { relation: EXACT, review_status: CONFIRMED });
    vi.spyOn(api, "getConceptAlignments").mockImplementation((id) => Promise.resolve(conceptWith(id, "Strom", [same("9", "Alt A"), same("8", "Alt B")])));

    await press(items(wrapper)[0], CONFIRM);

    const way = items(wrapper)[0].get("[data-test=alignment-rival]");
    expect(way.text()).toContain("Alt A");
    expect(way.text()).toContain("Alt B");
    expect(way.text()).toContain("Nur einer kann gleichwertig sein");
  });

  it("names an occupation as one, looks it up as one and reads its links after a lost answer", async () => {
    const occupation = { id: "k1", revision: 3, concept_class: "occupation" as const, label: "Elektroniker/in", qualifier: "", definition: null };
    const server = serve([proposalOf("1", "Elektroniker/in", { system: "esco", concept: occupation, alignment: alignmentOf("1", "Elektroniker", { system: "esco" }) })]);
    const found = vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([]));
    const looked = vi.spyOn(api, "getConceptAlignments").mockImplementation((id) =>
      Promise.resolve({ ...occupation, id, alignments: [alignmentOf("1", "Elektroniker", { system: "esco", review_status: CONFIRMED, revision: 2 })], introductions: {} }),
    );
    const wrapper = await page();
    expect(items(wrapper)[0].get("h3").text()).toMatch(/Beruf · ESCO$/);

    await press(items(wrapper)[0], OTHER);
    await wrapper.get("[role=combobox]").setValue("Elektro");
    await vi.waitFor(() => expect(found.mock.calls).toEqual([["esco", "Elektro", "occupation"]]));
    await press(items(wrapper)[0], t("interpretation.picker.cancel"));
    vi.mocked(api.reviewAlignment).mockImplementationOnce(() => {
      server.items = [];
      return Promise.reject(new ApiError("network", 0));
    });
    await press(items(wrapper)[0], CONFIRM);

    expect(looked).toHaveBeenCalledWith("k1");
    expect(items(wrapper)).toHaveLength(0);
    expect(said(wrapper)).toContain("Verknüpft: „Elektroniker/in“ mit „Elektroniker“.");
  });

  it("without an answer looks what became of the decision before it says anything", async () => {
    const server = serve(three());
    const wrapper = await page();
    vi.mocked(api.reviewAlignment).mockImplementationOnce(() => {
      server.items = server.items.slice(1); // it took effect, its answer was lost
      return Promise.reject(new ApiError("network", 0));
    });
    vi.spyOn(api, "getConceptAlignments").mockImplementation((id) =>
      Promise.resolve(conceptWith(id, "Strom", [alignmentOf("1", "Strom (Eintrag)", { review_status: CONFIRMED, revision: 2 })])),
    );

    await press(items(wrapper)[0], CONFIRM);

    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    await press(wrapper.get(".concept-said"), UNDO);
    expect(vi.mocked(api.reviewAlignment).mock.calls[1]).toEqual(["1", { status: "proposed", revision: 2 }]);
  });

  it("that is not known says so, and looks again on the reader's word", async () => {
    const server = serve(three());
    const wrapper = await page();
    vi.mocked(api.reviewAlignment).mockImplementationOnce(() => {
      server.items = server.items.slice(1);
      return Promise.reject(new ApiError("network", 0));
    });
    const looked = vi.spyOn(api, "getConceptAlignments").mockRejectedValueOnce(new ApiError("network", 0));
    await press(items(wrapper)[0], REJECT);
    expect(items(wrapper)[0].get("[role=alert]").text()).toContain(t("conceptReview.failed.unknown"));

    // told no more at the concept: rejected
    looked.mockImplementation((id) => Promise.resolve(conceptWith(id, "Strom", [])));
    await press(items(wrapper)[0], t("conceptReview.failed.lookAgain"));

    expect(api.reviewAlignment).toHaveBeenCalledTimes(1);
    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
  });
});

describe("an entry chosen by hand", () => {
  it("is searched, looked at and linked with its relation; the case goes, the focus on", async () => {
    serve([caseOf("1", "Folge"), proposalOf("2", "Kraft")]);
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000001", "Folge (Mathematik)")]));
    const wrapper = await page();
    expect(buttonNames(items(wrapper)[0])).toEqual([CHOOSE, NONE_FITS]);

    await press(items(wrapper)[0], CHOOSE);
    await pick(wrapper, "Folge");
    const [item] = items(wrapper);
    expect(item.find("[role=combobox]").exists()).toBe(false);
    expect(item.get("a[target]").attributes("href")).toBe("https://www.wikidata.org/entity/Q900000001");
    expect(relation(item).element.value).toBe(CLOSE);
    expect(document.activeElement).toBe(button(item, LINK).element);
    await relation(item).setValue(BROAD);
    await press(item, LINK);

    expect(vi.mocked(api.setAlignment).mock.calls).toEqual([["k1", { system: "wikidata", entry_id: "Q900000001", relation: BROAD, revision: 3 }]]);
    expect(names(wrapper)).toEqual(["Kraft"]);
    expect(focused()).toContain("Kraft");
    expect(said(wrapper)).toBe("Verknüpft: „Folge“ mit „Folge (Mathematik)“.");
    await press(wrapper.get(".concept-said"), UNDO);
    expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([["new", { status: "proposed", revision: 1 }]]);
    // the case does not come back: the entry is a proposal now
    expect(said(wrapper)).toContain("„Folge (Mathematik)“ ist jetzt ein Vorschlag");
  });

  it("takes the place of the proposal, which is rejected as a decision of its own", async () => {
    serve(three());
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000001", "Anderer Strom")]));
    const wrapper = await page();

    await press(items(wrapper)[0], OTHER);
    await pick(wrapper, "Strom");
    await press(items(wrapper)[0], LINK);

    expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([["1", { status: "rejected", revision: 1 }]]);
    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
    expect(focused()).toContain("Kraft");
    expect(said(wrapper)).toBe("Ersetzt: „Strom“ ist jetzt mit „Anderer Strom“ verknüpft, „Strom (Eintrag)“ ist verworfen.");
    // one button beside two decisions would not say which it takes back: the link leads to both
    expect(buttonNames(wrapper.get(".concept-said"))).toEqual([]);
    expect(wrapper.get(".concept-said a").text()).toBe("Ansehen oder zurücknehmen");
    const [rejected, linked] = decided(wrapper).findAll("ol > li");
    expect(rejected.text()).toContain("Strom (Eintrag)");
    expect(linked.text()).toContain("Anderer Strom");
    await press(rejected, UNDO);
    expect(vi.mocked(api.reviewAlignment).mock.calls[1]).toEqual(["1", { status: "proposed", revision: 2 }]);
    expect(buttonNames(linked)).toEqual([UNDO]);
  });

  it("stands where the proposal could not be rejected, which waits on, and says so", async () => {
    serve(three());
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000001", "Anderer Strom")]));
    const wrapper = await page();
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(new ApiError("server", 429, "rate_limited"));

    await press(items(wrapper)[0], OTHER);
    await pick(wrapper, "Strom");
    await press(items(wrapper)[0], LINK);

    expect(api.setAlignment).toHaveBeenCalledTimes(1);
    expect(names(wrapper)).toEqual(["Strom", "Kraft", "Arbeit"]);
    expect(said(wrapper)).toBe(
      "Verknüpft, aber nichts verworfen: „Strom“ ist mit „Anderer Strom“ verknüpft. „Strom (Eintrag)“ ließ sich nicht verwerfen und wartet weiter auf deine Entscheidung.",
    );
    expect(decided(wrapper).findAll("ol > li")).toHaveLength(1);
    expect(items(wrapper)[0].find("[role=combobox]").exists()).toBe(false);
    expect(focused()).toContain("Strom");
    await press(wrapper.get(".concept-said"), UNDO);
    expect(vi.mocked(api.reviewAlignment).mock.calls[1]).toEqual(["new", { status: "proposed", revision: 1 }]);
  });

  it("stands where no answer tells whether the proposal was rejected, and says that this is not known", async () => {
    const server = serve(three());
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000001", "Anderer Strom")]));
    vi.spyOn(api, "getConceptAlignments").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await page();
    vi.mocked(api.reviewAlignment).mockImplementationOnce(() => {
      server.items = server.items.slice(1);
      return Promise.reject(new ApiError("network", 0));
    });

    await press(items(wrapper)[0], OTHER);
    await pick(wrapper, "Strom");
    await press(items(wrapper)[0], LINK);

    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
    expect(said(wrapper)).toContain("Verknüpft, aber vielleicht nichts verworfen: „Strom“ ist mit „Anderer Strom“ verknüpft.");
    expect(said(wrapper)).toContain("Ob „Strom (Eintrag)“ verworfen ist, ist nicht bekannt");
  });

  it("rejects nothing where it is the proposal's own", async () => {
    const server = serve(three());
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900001", "Strom (Eintrag)")]));
    const wrapper = await page();
    vi.mocked(api.setAlignment).mockImplementationOnce(() => {
      server.items = server.items.slice(1);
      return Promise.resolve({ id: "1", revision: 2 });
    });

    await press(items(wrapper)[0], OTHER);
    await pick(wrapper, "Strom");
    await press(items(wrapper)[0], LINK);

    expect(api.reviewAlignment).not.toHaveBeenCalled();
    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
    expect(said(wrapper)).toBe("Verknüpft: „Strom“ mit „Strom (Eintrag)“.");
    expect(decided(wrapper).findAll("ol > li")).toHaveLength(1);
  });

  it("is looked for again by the words typed before", async () => {
    serve(three());
    const found = vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000001", "Anderer Strom")]));
    const wrapper = await page();
    await press(items(wrapper)[0], OTHER);
    await pick(wrapper, "Strom");

    await press(items(wrapper)[0], "Anderen suchen");

    expect(wrapper.get<HTMLInputElement>("[role=combobox]").element.value).toBe("Strom");
    expect(wrapper.findAll("[role=option]")).toHaveLength(1);
    expect(found).toHaveBeenCalledTimes(2);
  });

  it("stays chosen, with its relation, after a refusal", async () => {
    serve([caseOf("1", "Folge")]);
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000001", "Folge (Mathematik)")]));
    const wrapper = await page();
    await press(items(wrapper)[0], CHOOSE);
    await pick(wrapper, "Folge");
    await relation(items(wrapper)[0]).setValue(BROAD);
    vi.mocked(api.setAlignment).mockRejectedValueOnce(stale("concept"));

    await press(items(wrapper)[0], LINK);

    const [item] = items(wrapper);
    expect(item.get("[role=alert]").text()).toContain("Jemand hat das inzwischen geändert");
    expect(item.text()).toContain("Folge (Mathematik)");
    expect(relation(item).element.value).toBe(BROAD);
  });

  it("may be sent once more where no answer came, and says so", async () => {
    serve([caseOf("1", "Folge")]);
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000001", "Folge (Mathematik)")]));
    const wrapper = await page();
    await press(items(wrapper)[0], CHOOSE);
    await pick(wrapper, "Folge");
    vi.mocked(api.setAlignment).mockRejectedValueOnce(new ApiError("network", 0));

    await press(items(wrapper)[0], LINK);
    expect(items(wrapper)[0].get("[role=alert]").text()).toContain(t("alignments.failed.noAnswer"));
    await press(items(wrapper)[0], LINK);

    expect(api.setAlignment).toHaveBeenCalledTimes(2);
    expect(items(wrapper)).toHaveLength(0);
  });

  it("is let go with Escape, the keyboard back at the button that opened it", async () => {
    serve(three());
    const wrapper = await page();
    await press(items(wrapper)[0], OTHER);

    await wrapper.get("[role=combobox]").trigger("keydown", { key: "Escape" });
    await flushPromises();

    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(document.activeElement).toBe(button(items(wrapper)[0], OTHER).element);
  });
});

describe("an exact link whose entry is gone, replaced by another exact one", () => {
  const REPLACED = { system: "wikidata", entry_id: "Q900000001", relation: EXACT, revision: 3 };
  const gone = (rel = EXACT) =>
    proposalOf("1", "Strom", { alignment: alignmentOf("1", "Strom (alt)", { relation: rel, review_status: CONFIRMED, revision: 4 }), target_gone: true });

  /** The page with the new entry chosen as the same, and the order in which the decisions are sent. */
  async function chosen(rel = EXACT) {
    const server = serve([gone(rel), proposalOf("2", "Kraft"), proposalOf("3", "Arbeit")]);
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000001", "Strom (neu)")]));
    const wrapper = await page();
    await press(items(wrapper)[0], OTHER);
    await pick(wrapper, "Strom");
    await relation(items(wrapper)[0]).setValue(EXACT);
    const order = () =>
      [
        ...vi.mocked(api.reviewAlignment).mock.invocationCallOrder.map((at) => [at, "review"] as const),
        ...vi.mocked(api.setAlignment).mock.invocationCallOrder.map((at) => [at, "set"] as const),
      ]
        .sort(([a], [b]) => a - b)
        .map(([, what]) => what);
    return { server, wrapper, order };
  }

  it("is rejected first, as it stands in the way", async () => {
    const { wrapper, order } = await chosen();

    await press(items(wrapper)[0], LINK);

    expect(order()).toEqual(["review", "set"]);
    expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([["1", { status: "rejected", revision: 4 }]]);
    expect(vi.mocked(api.setAlignment).mock.calls).toEqual([["k1", REPLACED]]);
    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
    expect(focused()).toContain("Kraft");
    expect(said(wrapper)).toBe("Ersetzt: „Strom“ ist jetzt mit „Strom (neu)“ verknüpft, „Strom (alt)“ ist verworfen.");
    expect(decided(wrapper).findAll("ol > li")).toHaveLength(2);
  });

  it("is rejected after where it stands in no way", async () => {
    const { wrapper, order } = await chosen(CLOSE);

    await press(items(wrapper)[0], LINK);

    expect(order()).toEqual(["set", "review"]);
  });

  it("leaves row and entry where the new one is refused, says what stands, and sets it alone the next time", async () => {
    const { wrapper, order } = await chosen();
    vi.mocked(api.setAlignment).mockRejectedValueOnce(new ApiError("server", 429, "rate_limited"));

    await press(items(wrapper)[0], LINK);

    expect(names(wrapper)).toEqual(["Strom", "Kraft", "Arbeit"]);
    const [item] = items(wrapper);
    expect(item.text()).toContain("Strom (neu)");
    expect(item.text()).toContain("Verworfener Eintrag");
    expect(relation(item).element.value).toBe(EXACT);
    expect(item.get("[role=alert]").text()).toContain(t("alignments.failed.set"));
    expect(said(wrapper)).toBe("Verworfen, aber noch nichts neu verknüpft: „Strom (alt)“ für „Strom“.");
    expect(buttonNames(wrapper.get(".concept-said"))).toEqual([UNDO]);
    // a decision elsewhere reads the list again: the server names the row no more, the page keeps it
    await press(items(wrapper)[1], CONFIRM);
    expect(names(wrapper)).toEqual(["Strom", "Arbeit"]);
    expect(items(wrapper)[0].text()).toContain("Strom (neu)");

    await press(items(wrapper)[0], LINK);

    expect(order()).toEqual(["review", "set", "review", "set"]);
    expect(names(wrapper)).toEqual(["Arbeit"]);
    expect(said(wrapper)).toBe("Verknüpft: „Strom“ mit „Strom (neu)“.");
  });

  it("comes back by the rejection's way back, where the new one was refused", async () => {
    const { wrapper } = await chosen();
    vi.mocked(api.setAlignment).mockRejectedValueOnce(new ApiError("server", 429, "rate_limited"));
    await press(items(wrapper)[0], LINK);
    vi.mocked(api.reviewAlignment).mockClear();
    vi.mocked(api.listAlignments).mockImplementation(() =>
      Promise.resolve({ items: [gone()], next: null, relations: [EXACT, CLOSE], labels: {} }),
    );

    await press(wrapper.get(".concept-said"), UNDO);

    expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([["1", { status: "confirmed", revision: 5, concept: { id: "k1", revision: 3 } }]]);
    expect(names(wrapper)).toEqual(["Strom"]);
    expect(items(wrapper)[0].text()).toContain("Verknüpfter Eintrag");
  });

  it("offers no rejection a second time once the choice is let go", async () => {
    const { wrapper } = await chosen();
    vi.mocked(api.setAlignment).mockRejectedValueOnce(new ApiError("server", 429, "rate_limited"));
    await press(items(wrapper)[0], LINK);

    await press(items(wrapper)[0], "Abbrechen");

    expect(buttonNames(items(wrapper)[0])).toEqual([OTHER]);
    expect(items(wrapper)[0].text()).not.toContain("gilt trotzdem weiter");
  });

  it("leaves no row of its system behind where another is chosen once the choice is let go", async () => {
    const { wrapper } = await chosen();
    vi.mocked(api.setAlignment).mockRejectedValueOnce(new ApiError("server", 429, "rate_limited"));
    await press(items(wrapper)[0], LINK);
    await press(items(wrapper)[0], "Abbrechen");

    await (field(wrapper, "Anzeigen") as unknown as { setValue: (value: string) => Promise<void> }).setValue("gnd");
    await flushPromises();

    expect(items(wrapper)).toHaveLength(0);
  });

  it("takes the concept's new revision where that changed between the two", async () => {
    const { wrapper } = await chosen();
    vi.mocked(api.setAlignment).mockRejectedValueOnce(stale("concept"));
    vi.spyOn(api, "getConceptAlignments").mockImplementation((id) => Promise.resolve({ ...conceptWith(id, "Stromstärke", []), revision: 8 }));

    await press(items(wrapper)[0], LINK);
    expect(items(wrapper)[0].get("h3").text()).toContain("Stromstärke");
    expect(items(wrapper)[0].text()).toContain("Strom (neu)");
    await press(items(wrapper)[0], LINK);

    expect(vi.mocked(api.setAlignment).mock.calls[1]).toEqual(["k1", { ...REPLACED, revision: 8 }]);
    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
  });

  it.each([
    ["the first press", 0],
    ["a later one", 1],
  ])("comes back at the concept's new revision, where %s was refused for the old one", async (_, before) => {
    const { wrapper } = await chosen();
    vi.spyOn(api, "getConceptAlignments").mockImplementation((id) => Promise.resolve({ ...conceptWith(id, "Stromstärke", []), revision: 8 }));
    if (before) {
      vi.mocked(api.setAlignment).mockRejectedValueOnce(new ApiError("server", 429, "rate_limited"));
      await press(items(wrapper)[0], LINK);
    }
    vi.mocked(api.setAlignment).mockRejectedValueOnce(stale("concept"));
    await press(items(wrapper)[0], LINK);
    vi.mocked(api.reviewAlignment).mockClear();

    await press(decided(wrapper), UNDO);

    expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([["1", { status: "confirmed", revision: 5, concept: { id: "k1", revision: 8 } }]]);
  });

  it("sets nothing where the rejection did not go through", async () => {
    const { wrapper } = await chosen();
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(new ApiError("server", 429, "rate_limited"));

    await press(items(wrapper)[0], LINK);

    expect(api.setAlignment).not.toHaveBeenCalled();
    expect(items(wrapper)[0].text()).toContain("Verknüpfter Eintrag");
    expect(items(wrapper)[0].text()).toContain("Strom (neu)");
    expect(wrapper.find("section[aria-labelledby=alignment-decisions]").exists()).toBe(false);
  });

  it("does not call the new one not linked where only its answer was lost", async () => {
    const { wrapper } = await chosen();
    vi.mocked(api.setAlignment).mockRejectedValueOnce(new ApiError("network", 0));

    await press(items(wrapper)[0], LINK);

    expect(items(wrapper)[0].get("[role=alert]").text()).toContain(t("alignments.failed.noAnswer"));
    expect(said(wrapper)).toBe("Verworfen: „Strom (alt)“ für „Strom“.");
  });

  it("is never offered as its own rival, where another made it exact meanwhile", async () => {
    const { server, wrapper } = await chosen(CLOSE);
    const looked = vi.spyOn(api, "getConceptAlignments");
    vi.mocked(api.setAlignment).mockRejectedValueOnce(
      new ApiError("server", 409, "exact_match_exists", "English.", { alignment_id: "1", concept_id: "k1" }),
    );
    const now = gone();
    server.items = [{ ...now, alignment: { ...now.alignment!, revision: 5 } }, ...server.items.slice(1)];

    await press(items(wrapper)[0], LINK);

    expect(wrapper.find("[data-test=alignment-rival]").exists()).toBe(false);
    expect(looked).not.toHaveBeenCalled();
    expect(items(wrapper)[0].get("[role=alert]").text()).toContain("Jemand hat das inzwischen geändert");
    // read again, it is replaced in the order that works
    await press(items(wrapper)[0], LINK);
    expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([["1", { status: "rejected", revision: 5 }]]);
    expect(names(wrapper)).toEqual(["Kraft", "Arbeit"]);
  });
});

describe("a case no entry fits", () => {
  it("is asked about before it is closed, and says that nothing takes it back", async () => {
    serve([caseOf("1", "Folge"), caseOf("2", "Masse")]);
    const wrapper = await page();

    await press(items(wrapper)[0], NONE_FITS);
    expect(api.closeAlignmentCase).not.toHaveBeenCalled();
    const dialog = wrapper.get("[aria-modal=true]");
    expect(dialog.text()).toContain("nicht zurücknehmen");
    await press(dialog, "Abbrechen");
    expect(api.closeAlignmentCase).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(button(items(wrapper)[0], NONE_FITS).element);

    await press(items(wrapper)[0], NONE_FITS);
    await press(wrapper.get("[aria-modal=true]"), NONE_FITS);

    expect(vi.mocked(api.closeAlignmentCase).mock.calls).toEqual([["k1", { system: "wikidata", revision: 3 }]]);
    expect(names(wrapper)).toEqual(["Masse"]);
    expect(focused()).toContain("Masse");
    expect(buttonNames(wrapper.get(".concept-said"))).toEqual([]);
    expect(buttonNames(decided(wrapper))).toEqual([]);
  });
});
