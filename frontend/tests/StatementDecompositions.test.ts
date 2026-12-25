import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as api from "@/api";
import { ApiError, type ConceptLink, type StatementInterpretation } from "@/api";
import ConceptPicker from "@/components/ConceptPicker.vue";
import RowInterpretation from "@/components/RowInterpretation.vue";
import { isolate } from "@/bidi";
import { rowsOf, type Row } from "@/documentTree";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";

import { describeViolations, violations } from "./axe";
import { conceptOf, decompositionOf, hitOf, linkOf, readOf } from "./interpretationFixtures";
import { deferred } from "./registerEntries";
import { SRC, cssRules, stylesOf } from "./sources";
import { CV, node_, statement_ } from "./treeFixtures";

let shown: VueWrapper | null = null;
let late = vi.fn<(words: string) => void>();

const rows = (revision = 1) => rowsOf([node_("a", { revision, statements: [statement_("s1", { revision })] })]);
const STATEMENT = rows().get("statement:s1") as Row;
const NODE = rows().get("node:a") as Row;

/** Each reading a fresh answer, the last one again once they are through. */
function reading(...answers: StatementInterpretation[]) {
  let at = 0;
  return vi
    .spyOn(api, "getStatementInterpretation")
    .mockImplementation(() => Promise.resolve(structuredClone(answers[Math.min(at++, answers.length - 1)] ?? readOf())));
}

/** Where a concept's name leads. */
const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: "/konzepte/:id", name: "concept", component: { template: "<p></p>" } }],
});

async function open(row = STATEMENT, editable = true): Promise<VueWrapper> {
  shown = mount(RowInterpretation, { props: { row, documentId: "d1", editable, onLate: late }, global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const status = (wrapper: VueWrapper) => wrapper.get("[data-test=row-interpretation-status]").text();
/** The buttons that change something here: not the way on to the next row. */
const acts = (wrapper: VueWrapper) => wrapper.findAll("button").filter((one) => !one.element.closest(".interpretation-next"));
const button = (wrapper: VueWrapper, label: string) => wrapper.findAll("button").filter((one) => one.text() === label);
/** The toggles that set the review status of what is named `name`. */
function toggles(wrapper: VueWrapper, name: string, at?: string) {
  const what = at ? t("interpretation.row.quotedAt", { name: isolate(name), at: isolate(at) }) : t("interpretation.row.quoted", { name: isolate(name) });
  const label = t("interpretation.row.review", { what });
  const group = wrapper.findAll("[role=group]").find((one) => document.getElementById(one.attributes("aria-labelledby") ?? "")?.textContent === label);
  return group?.findAll("button") ?? [];
}

beforeEach(() => {
  vi.restoreAllMocks();
  late = vi.fn();
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
  document.body.innerHTML = "";
});

describe("all of a row confirmed at once", () => {
  const all = (wrapper: VueWrapper) => button(wrapper, t("interpretation.row.confirmAll"))[0];
  const confirmed = { review_status: CV + "rev_confirmed" };
  const rejected = { review_status: CV + "rev_rejected" };
  /** One of each: what stands open, and what is outdated, decided on or beneath something that is. */
  const mixed = () =>
    readOf({
      decompositions: [
        decompositionOf("z1", {
          revision: 3,
          links: [linkOf("l1", conceptOf("k1", "Spannung")), linkOf("l2", conceptOf("k2", "Strom"), confirmed), linkOf("l3", conceptOf("k3", "Druck"), rejected)],
        }),
        decompositionOf("z2", { stale: true, links: [linkOf("l4", conceptOf("k1", "Spannung"))] }),
        decompositionOf("z3", { ...rejected, links: [linkOf("l5", conceptOf("k1", "Spannung"))] }),
        decompositionOf("z4", { ...confirmed, links: [linkOf("l6", conceptOf("k1", "Spannung"), { revision: 7 })] }),
      ],
      links: [linkOf("l7", conceptOf("k2", "Strom"), { applies: false }), linkOf("l8", conceptOf("k2", "Strom"), { stale: true })],
    });
  const done = () => readOf({ decompositions: [decompositionOf("z1", { ...confirmed, links: [linkOf("l1", conceptOf("k1", "Spannung"), confirmed)] })] });

  it("sends what stands open in one request, as it was read, says how many, the keyboard on the way on", async () => {
    vi.spyOn(api, "getNextInterpretation").mockResolvedValue({ kind: null, id: null, position: null, total: 5 });
    const sent = vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [] });
    reading(mixed(), done());
    const wrapper = await open();
    expect(await violations(wrapper.html())).toEqual([]);

    (all(wrapper)?.element as HTMLElement).focus();
    await all(wrapper)?.trigger("click");
    await flushPromises();

    expect(sent.mock.calls).toEqual([
      [
        "d1",
        "confirmed",
        [
          { kind: "decomposition", id: "z1", revision: 3 },
          { kind: "concept_link", id: "l1", revision: 1 },
          { kind: "concept_link", id: "l6", revision: 7 },
        ],
      ],
    ]);
    expect(status(wrapper)).toBe(t("interpretation.row.confirmedAll", { count: 3 }));
    expect(all(wrapper)).toBeUndefined();
    expect(document.activeElement).toBe(wrapper.get(".interpretation-next button").element);
  });

  it("is not offered for a single one: its own toggle does it", async () => {
    reading(readOf({ decompositions: [decompositionOf("z1", { links: [] })] }));

    expect(all(await open())).toBeUndefined();
  });

  it("reads the row again where one was changed meanwhile, and says that nothing was set", async () => {
    vi.spyOn(api, "getNextInterpretation").mockResolvedValue({ kind: null, id: null, position: null, total: 5 });
    vi.spyOn(api, "reviewInterpretation").mockRejectedValue(new ApiError("server", 409, "stale_revision"));
    const read = reading(mixed());
    const wrapper = await open();

    await all(wrapper)?.trigger("click");
    await flushPromises();

    expect(read).toHaveBeenCalledTimes(2);
    expect(status(wrapper)).toBe(t("interpretation.row.changed"));
  });

  it("says why it failed otherwise, is asked once however often it is pressed, and stays to press again", async () => {
    const answer = deferred<{ revisions: [] }>();
    const sent = vi.spyOn(api, "reviewInterpretation").mockReturnValue(answer.promise);
    const read = reading(mixed());
    const wrapper = await open();

    (all(wrapper)?.element as HTMLElement).focus();
    await all(wrapper)?.trigger("click");
    await all(wrapper)?.trigger("click");
    expect(sent).toHaveBeenCalledTimes(1);
    answer.reject(new ApiError("network", 0));
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.row.reviewFailed"));
    expect(document.activeElement).toBe(all(wrapper)?.element);
    expect(read).toHaveBeenCalledTimes(1);
  });

  it("is told in the panel's line where another row was chosen before it failed", async () => {
    const answer = deferred<{ revisions: [] }>();
    vi.spyOn(api, "reviewInterpretation").mockReturnValue(answer.promise);
    reading(mixed());
    const wrapper = await open();
    await all(wrapper)?.trigger("click");
    wrapper.unmount();
    shown = null;

    answer.reject(new ApiError("server", 409, "stale_revision"));
    await flushPromises();

    expect(late.mock.lastCall?.[0]).toContain(t("interpretation.row.all"));
  });
});

describe("a statement's decompositions", () => {
  it("names what is generated in words, not by colour alone", async () => {
    reading(readOf());
    const wrapper = await open();

    const mark = wrapper.get(".marks");
    expect(mark.text()).toContain("Maschinell erzeugt, noch nicht geprüft");
    expect(mark.find("svg").exists()).toBe(true);
    expect(mark.text()).toContain("Sicherheit: hoch");
    expect(wrapper.findAll(".marks")[1]?.text()).toContain("Sicherheit: mittel");
    const found = await violations(wrapper.html());
    expect(found, describeViolations(found)).toEqual([]);
  });

  it("tells what a person decided and what a person chose apart from it", async () => {
    reading(
      readOf({
        decompositions: [
          decompositionOf("z1", {
            review_status: CV + "rev_confirmed",
            links: [linkOf("l1", conceptOf("k1", "Spannung"), { origin: CV + "orig_human", confidence: null, review_status: CV + "rev_confirmed" })],
          }),
        ],
      }),
    );
    const wrapper = await open();
    const [own, link] = wrapper.findAll(".marks");

    expect(own?.text()).toContain(t("interpretation.marks.machine.confirmed"));
    expect(link?.text()).toBe(t("interpretation.marks.human"));
    expect(link?.find("svg").exists()).toBe(false);
  });

  it("shows the action, its object and the lists' values in words, and leaves out what is not given", async () => {
    reading(readOf());
    const wrapper = await open();

    expect(wrapper.findAll("dt").map((one) => one.text())).toEqual(["Handlung", "Operator", "Gegenstand"]);
    expect(wrapper.findAll("dd").map((one) => one.text())).toEqual(["messen", "messen (Operator)", "die Spannung"]);
    expect(wrapper.text()).toContain(t("interpretation.concepts.states.proposed"));
  });

  it("says in German what the back check found, not by its codes", async () => {
    reading(readOf({ decompositions: [decompositionOf("z1", { checks: ["object_not_verbatim", "lemma_unknown"], confidence: "low" })] }));
    const text = (await open()).text();

    expect(text).toContain("Der Gegenstand steht so nicht in der Aussage.");
    expect(text).toContain("Für diese Handlung kennt die Liste der Operatoren noch keinen Eintrag.");
    expect(text).not.toMatch(/verbatim|lemma_/);
    expect(text).toContain("Sicherheit: niedrig");
  });

  it("says that a decomposition is outdated", async () => {
    reading(readOf({ decompositions: [decompositionOf("z1", { stale: true, links: [linkOf("l1", conceptOf("k1", "Spannung"), { stale: true })] })] }));
    const wrapper = await open();

    expect(wrapper.get(".marks").text()).toContain("Überholt");
    expect(wrapper.text()).toContain(t("interpretation.row.stale"));
    expect(wrapper.text()).toContain(t("interpretation.row.staleReplaced"));
    // it and its concept may be turned down, not confirmed; no concept is chosen for it
    expect(acts(wrapper).map((one) => one.text())).toEqual(["Vorgeschlagen", "Verworfen", "Vorgeschlagen", "Verworfen"]);
  });

  it("offers to take back the decision that keeps an outdated one", async () => {
    reading(
      readOf({ decompositions: [decompositionOf("z1", { stale: true, review_status: CV + "rev_confirmed", links: [] })] }),
      readOf({ decompositions: [decompositionOf("z1", { stale: true, links: [] })] }),
    );
    const sent = vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [{ id: "z1", revision: 4 }] });
    const wrapper = await open();
    expect(wrapper.text()).toContain(t("interpretation.row.staleDecided"));
    expect(toggles(wrapper, "messen").map((one) => one.text())).toEqual(["Vorgeschlagen", "Bestätigt", "Verworfen"]);

    toggles(wrapper, "messen")[0]?.element.focus();
    await toggles(wrapper, "messen")[0]?.trigger("click");
    await flushPromises();

    expect(sent).toHaveBeenCalledWith("d1", "proposed", [{ kind: "decomposition", id: "z1", revision: 3 }]);
    expect(toggles(wrapper, "messen").map((one) => one.text())).toEqual(["Vorgeschlagen", "Verworfen"]);
    expect(document.activeElement).toBe(toggles(wrapper, "messen")[0]?.element);
  });

  it("says that no run replaces an outdated one a person chose a concept for, and lets it be rejected", async () => {
    const sent = vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [{ id: "z1", revision: 4 }] });
    reading(readOf({ decompositions: [decompositionOf("z1", { stale: true, links: [linkOf("l1", conceptOf("k1", "Spannung"), { stale: true, origin: CV + "orig_human", review_status: CV + "rev_confirmed" })] })] }));

    const wrapper = await open();
    expect(wrapper.text()).toContain(t("interpretation.row.staleKept"));
    await toggles(wrapper, "messen").find((one) => one.text() === "Verworfen")?.trigger("click");
    expect(sent).toHaveBeenCalledWith("d1", "rejected", [{ kind: "decomposition", id: "z1", revision: 3 }]);
  });

  it("only reads what applies no more, saying so", async () => {
    reading(readOf({ decompositions: [decompositionOf("z1", { applies: false, links: [] })] }));
    const wrapper = await open();

    expect(wrapper.text()).toContain(t("interpretation.row.notApplies"));
    expect(acts(wrapper)).toHaveLength(0);
  });

  it("shows texts of the document as text, never as markup", async () => {
    reading(readOf({ decompositions: [decompositionOf("z1", { action_text: "<img src=x>", links: [linkOf("l1", conceptOf("k1", "<b>x</b>", { language: "en" }))] })] }));
    const wrapper = await open();

    expect(wrapper.find("img").exists()).toBe(false);
    expect(wrapper.find("b").exists()).toBe(false);
    expect(wrapper.get("[lang=en]").text()).toBe("<b>x</b>");
  });
});

describe("a concept a row is linked to", () => {
  it.each([
    ["to change", true],
    ["to read alone", false],
  ])("leads from a row's concept to its page: %s", async (_, editable) => {
    reading(readOf({ decompositions: [decompositionOf("z1", { links: [linkOf("l1", conceptOf("k1", "Spannung", { qualifier: "Elektrik" }))] })] }));
    const wrapper = await open(STATEMENT, editable);

    expect(wrapper.get(".concept-links a").text()).toBe("Spannung (Elektrik)");
    expect(wrapper.get(".concept-links a").attributes("href")).toBe("/konzepte/k1");
  });
});

describe("a review of it", () => {
  it("sets the status at the revision read, says so and keeps the keyboard on the toggle", async () => {
    reading(readOf(), readOf({ decompositions: [decompositionOf("z1", { revision: 4, review_status: CV + "rev_confirmed" })] }));
    const sent = vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [{ id: "z1", revision: 4 }] });
    const wrapper = await open();

    const confirm = toggles(wrapper, "messen")[1];
    confirm?.element.focus();
    await confirm?.trigger("click");
    await flushPromises();

    expect(sent).toHaveBeenCalledWith("d1", "confirmed", [{ kind: "decomposition", id: "z1", revision: 3 }]);
    expect(status(wrapper)).toBe(`„${isolate("messen")}“: Bestätigt.`);
    expect(toggles(wrapper, "messen")[1]?.attributes("aria-pressed")).toBe("true");
    expect(document.activeElement).toBe(toggles(wrapper, "messen")[1]?.element);
  });

  it("sets a link's by its own", async () => {
    reading(readOf());
    const sent = vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [{ id: "l1", revision: 2 }] });
    const wrapper = await open();

    await toggles(wrapper, "Spannung", "messen")[2]?.trigger("click");
    await flushPromises();

    expect(sent).toHaveBeenCalledWith("d1", "rejected", [{ kind: "concept_link", id: "l1", revision: 1 }]);
  });

  it("reads again what was changed meanwhile, and says to decide anew", async () => {
    const read = reading(readOf(), readOf({ decompositions: [decompositionOf("z1", { revision: 9, object_text: "den Strom" })] }));
    vi.spyOn(api, "reviewInterpretation").mockRejectedValue(new ApiError("server", 409, "stale_revision"));
    const wrapper = await open();

    await toggles(wrapper, "messen")[1]?.trigger("click");
    await flushPromises();

    expect(read).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain("den Strom");
    expect(status(wrapper)).toBe(t("interpretation.row.changed"));
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
  });

  it("says a failure where it was asked, nothing changed", async () => {
    reading(readOf());
    vi.spyOn(api, "reviewInterpretation").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open();

    await toggles(wrapper, "messen")[1]?.trigger("click");
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.row.reviewFailed"));
    expect(toggles(wrapper, "messen")[0]?.attributes("aria-pressed")).toBe("true");
  });

  it("is sent once however often a toggle is pressed", async () => {
    reading(readOf());
    const sent = vi.spyOn(api, "reviewInterpretation").mockReturnValue(deferred<{ revisions: [] }>().promise);
    const wrapper = await open();

    await toggles(wrapper, "messen")[1]?.trigger("click");
    await toggles(wrapper, "messen")[2]?.trigger("click");

    expect(sent).toHaveBeenCalledTimes(1);
    expect(toggles(wrapper, "messen")[1]?.attributes("aria-disabled")).toBe("true");
  });

  it("names the action in the groups and buttons of a concept two decompositions have", async () => {
    const twice = ["messen", "berechnen"].map((action, at) =>
      decompositionOf(`z${at}`, { action_text: action, links: [linkOf(`l${at}`, conceptOf("k1", "Spannung"))] }),
    );
    reading(readOf({ decompositions: twice }));
    const wrapper = await open();

    expect(toggles(wrapper, "Spannung", "messen")).toHaveLength(3);
    expect(toggles(wrapper, "Spannung", "berechnen")).toHaveLength(3);
    const names = button(wrapper, t("interpretation.concepts.other")).map((one) => one.attributes("aria-label"));
    expect(names[0]).toContain("messen");
    expect(names[1]).toContain("berechnen");
  });

  it.each([
    ["a failure", new ApiError("network", 0), () => t("interpretation.row.reviewFailed")],
    ["a change meanwhile", new ApiError("server", 409, "stale_revision"), () => t("interpretation.row.changedLate")],
  ])("that did not succeed after another row was chosen is told with the row's name: %s", async (_, error, words) => {
    const read = reading(readOf());
    const answer = deferred<{ revisions: [] }>();
    vi.spyOn(api, "reviewInterpretation").mockReturnValue(answer.promise);
    const wrapper = await open();
    await toggles(wrapper, "messen")[1]?.trigger("click");

    wrapper.unmount();
    shown = null;
    answer.reject(error);
    await flushPromises();

    expect(late).toHaveBeenCalledTimes(1);
    expect(late.mock.calls[0]?.[0]).toContain("Aussage s1");
    expect(late.mock.calls[0]?.[0]).toContain(words());
    expect(read).toHaveBeenCalledTimes(1);
  });

  it("offers no concept to choose at a rejected decomposition", async () => {
    reading(readOf({ decompositions: [decompositionOf("z1", { review_status: CV + "rev_rejected" })] }));
    const wrapper = await open();

    expect(toggles(wrapper, "messen")).toHaveLength(3);
    expect(toggles(wrapper, "Spannung", "messen")).toHaveLength(0);
    expect(button(wrapper, t("interpretation.concepts.other"))).toHaveLength(0);
    expect(button(wrapper, t("interpretation.concepts.add"))).toHaveLength(0);
  });
});

describe("another concept", () => {
  const linked = () =>
    readOf({
      decompositions: [
        decompositionOf("z1", {
          links: [
            linkOf("l1", conceptOf("k1", "Spannung"), { review_status: CV + "rev_rejected", revision: 2 }),
            linkOf("l2", conceptOf("k2", "Strom", { state: "confirmed" }), { origin: CV + "orig_human", review_status: CV + "rev_confirmed", confidence: null }),
          ],
        }),
      ],
    });

  /** Opens the picker by the button named `label`, searches and takes the first hit. */
  async function choose(wrapper: VueWrapper, label: string): Promise<void> {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    await button(wrapper, label)[0]?.trigger("click");
    await wrapper.get("[role=combobox]").setValue("Strom");
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
    await wrapper.get("[role=option]").trigger("click");
    await flushPromises();
  }

  it("is linked in place of the one there, the keyboard at the new link", async () => {
    reading(readOf(), linked());
    const found = vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k2", "Strom")]));
    const sent = vi.spyOn(api, "linkConcept").mockResolvedValue({ id: "l2" });
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.other"));

    expect(found).toHaveBeenCalledWith("Strom", { documentId: "d1", conceptClass: "content", limit: 20 });
    expect(sent).toHaveBeenCalledWith("d1", { kind: "decomposition", id: "z1" }, "k2", { id: "l1", revision: 1 });
    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(status(wrapper)).toBe(t("interpretation.concepts.chosenInstead", { name: isolate("Strom"), was: isolate("Spannung") }));
    expect(document.activeElement?.textContent).toContain("Strom");
  });

  /** A decomposition with "Spannung" open and "Strom" as `other` says; after `spannung`'s changes. */
  const both = (strom: Partial<ConceptLink>, spannung: Partial<ConceptLink> = {}) =>
    readOf({
      decompositions: [
        decompositionOf("z1", {
          links: [
            linkOf("l1", conceptOf("k1", "Spannung"), spannung),
            linkOf("l2", conceptOf("k2", "Strom"), { revision: 7, ...strom }),
          ],
        }),
      ],
    });
  const REJECTED = CV + "rev_rejected";
  const CONFIRMED = CV + "rev_confirmed";
  const strom = () => vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k2", "Strom")]));

  it("already confirmed there only takes the one replaced away, told as one act", async () => {
    reading(both({ review_status: CONFIRMED }), both({ review_status: CONFIRMED }, { review_status: REJECTED, revision: 2 }));
    strom();
    const linked = vi.spyOn(api, "linkConcept");
    const reviewed = vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [{ id: "l1", revision: 2 }] });
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.other"));

    expect(linked).not.toHaveBeenCalled();
    expect(reviewed.mock.calls).toEqual([["d1", "rejected", [{ kind: "concept_link", id: "l1", revision: 1 }]]]);
    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(status(wrapper)).toBe(t("interpretation.concepts.chosenInstead", { name: isolate("Strom"), was: isolate("Spannung") }));
    expect(document.activeElement?.textContent).toContain("Strom");
  });

  it.each<[string, Partial<ConceptLink>]>([
    ["rejected there before", { review_status: REJECTED }],
    ["confirmed there for an older wording", { review_status: CONFIRMED, stale: true }],
  ])("%s is chosen anew first, then the one replaced turned down", async (_, before) => {
    reading(both(before), both({ review_status: CONFIRMED }, { review_status: REJECTED, revision: 2 }));
    strom();
    const order: string[] = [];
    const linked = vi.spyOn(api, "linkConcept").mockImplementation(() => (order.push("link"), Promise.resolve({ id: "l2" })));
    const reviewed = vi
      .spyOn(api, "reviewInterpretation")
      .mockImplementation(() => (order.push("review"), Promise.resolve({ revisions: [{ id: "l1", revision: 2 }] })));
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.other"));

    expect(order).toEqual(["link", "review"]);
    expect(linked).toHaveBeenCalledWith("d1", { kind: "decomposition", id: "z1" }, "k2", { id: "l2", revision: 7 });
    expect(reviewed).toHaveBeenCalledWith("d1", "rejected", [{ kind: "concept_link", id: "l1", revision: 1 }]);
    expect(status(wrapper)).toBe(t("interpretation.concepts.chosenInstead", { name: isolate("Strom"), was: isolate("Spannung") }));
  });

  it("says what stands where only the first of the two succeeded", async () => {
    const read = reading(both({ review_status: REJECTED }), both({ review_status: CONFIRMED }));
    strom();
    vi.spyOn(api, "linkConcept").mockResolvedValue({ id: "l2" });
    vi.spyOn(api, "reviewInterpretation").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.other"));

    expect(read).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(wrapper.get("[role=alert]").text()).toContain(
      t("interpretation.concepts.halfDone", { name: isolate("Strom"), was: isolate("Spannung") }),
    );
    expect(document.activeElement?.textContent).toContain("Strom");
  });

  it.each([
    ["rejected by hand", both({ review_status: CONFIRMED }, { review_status: REJECTED, revision: 2 })],
    ["gone", readOf({ decompositions: [decompositionOf("z1", { links: [linkOf("l2", conceptOf("k2", "Strom"), { review_status: CONFIRMED })] })] })],
  ])("says so no longer once the old one is %s", async (_, later) => {
    reading(both({ review_status: REJECTED }), both({ review_status: CONFIRMED }), later);
    strom();
    vi.spyOn(api, "linkConcept").mockResolvedValue({ id: "l2" });
    vi.spyOn(api, "reviewInterpretation").mockRejectedValueOnce(new ApiError("network", 0)).mockResolvedValue({ revisions: [] });
    const wrapper = await open();
    await choose(wrapper, t("interpretation.concepts.other"));
    expect(wrapper.find("[role=alert]").exists()).toBe(true);

    await toggles(wrapper, "Spannung", "messen")[2]?.trigger("click");
    await flushPromises();

    expect(wrapper.find("[role=alert]").exists()).toBe(false);
  });

  it("let go takes its refusal along", async () => {
    reading(readOf());
    strom();
    vi.spyOn(api, "linkConcept").mockRejectedValue(new ApiError("server", 409, "concept_decided"));
    const wrapper = await open();
    await choose(wrapper, t("interpretation.concepts.other"));

    await button(wrapper, t("interpretation.picker.cancel"))[0]?.trigger("click");

    expect(wrapper.find("[role=alert]").exists()).toBe(false);
  });

  it("leaves the keyboard at the button where the new link was not read", async () => {
    vi.spyOn(api, "getStatementInterpretation").mockResolvedValueOnce(readOf()).mockRejectedValue(new ApiError("network", 0));
    strom();
    vi.spyOn(api, "linkConcept").mockResolvedValue({ id: "l2" });
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.other"));

    expect(document.activeElement).toBe(button(wrapper, t("interpretation.concepts.other"))[0]?.element);
  });

  it("is sent once however often it is taken", async () => {
    reading(readOf());
    strom();
    const sent = vi.spyOn(api, "linkConcept").mockReturnValue(deferred<{ id: string }>().promise);
    const wrapper = await open();
    await choose(wrapper, t("interpretation.concepts.other"));

    // past the picker's own guard
    wrapper.getComponent(ConceptPicker).vm.$emit("choose", hitOf("k3", "Leistung"));
    await flushPromises();

    expect(sent).toHaveBeenCalledTimes(1);
  });

  it("chosen anew for an outdated link is that link, not put in place of itself", async () => {
    vi.spyOn(api, "getNodeInterpretation").mockImplementation(() =>
      Promise.resolve({ node_id: "a", links: [linkOf("l2", conceptOf("k2", "Strom"), { stale: true, review_status: CONFIRMED })] }),
    );
    strom();
    const sent = vi.spyOn(api, "linkConcept").mockResolvedValue({ id: "l2" });
    const wrapper = await open(NODE);

    await choose(wrapper, t("interpretation.concepts.other"));

    expect(sent).toHaveBeenCalledWith("d1", { kind: "node", id: "a" }, "k2", { id: "l2", revision: 1 });
    expect(status(wrapper)).toBe(t("interpretation.concepts.chosen", { name: isolate("Strom") }));
  });

  it("reads again where the link to replace is gone", async () => {
    const read = reading(readOf());
    strom();
    vi.spyOn(api, "linkConcept").mockRejectedValue(new ApiError("server", 404, "no_link"));
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.other"));

    expect(read).toHaveBeenCalledTimes(2);
    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.row.changed"));
  });

  it("is a competency where a competency is replaced", async () => {
    const competency = linkOf("l1", conceptOf("k1", "Spannung messen", { concept_class: "competency" }), { relation: "expresses" });
    reading(readOf({ decompositions: [decompositionOf("z1", { links: [competency] })] }));
    const found = strom();
    vi.spyOn(api, "linkConcept").mockResolvedValue({ id: "l1" });
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.other"));

    expect(found).toHaveBeenCalledWith("Strom", { documentId: "d1", conceptClass: "competency", limit: 20 });
  });

  it("added is sent without a link to replace, but names one to the same concept already there", async () => {
    reading(readOf());
    const found = vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k2", "Strom")]));
    const sent = vi.spyOn(api, "linkConcept").mockResolvedValue({ id: "l1" });
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.add"));
    expect(sent).toHaveBeenLastCalledWith("d1", { kind: "decomposition", id: "z1" }, "k2", null);

    found.mockImplementation(() => Promise.resolve([hitOf("k1", "Spannung")]));
    await choose(wrapper, t("interpretation.concepts.add"));
    expect(sent).toHaveBeenLastCalledWith("d1", { kind: "decomposition", id: "z1" }, "k1", { id: "l1", revision: 1 });
  });

  it("keeps what was typed where the link was changed meanwhile, and goes on from how it stands now", async () => {
    reading(readOf(), readOf({ decompositions: [decompositionOf("z1", { links: [linkOf("l1", conceptOf("k1", "Spannung"), { revision: 5 })] })] }));
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k2", "Strom")]));
    const sent = vi.spyOn(api, "linkConcept").mockRejectedValueOnce(new ApiError("server", 409, "stale_revision")).mockResolvedValue({ id: "l1" });
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.other"));

    const field = wrapper.get<HTMLInputElement>("[role=combobox]");
    expect(field.element.value).toBe("Strom");
    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.row.changed"));
    await field.trigger("keydown", { key: "ArrowDown" });
    await field.trigger("keydown", { key: "ArrowDown" });
    await field.trigger("keydown", { key: "Enter" });
    await flushPromises();
    expect(sent).toHaveBeenLastCalledWith("d1", { kind: "decomposition", id: "z1" }, "k2", { id: "l1", revision: 5 });
  });

  it("says why it was refused, in the page's words, beside what was typed", async () => {
    reading(readOf());
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k2", "Strom")]));
    vi.spyOn(api, "linkConcept").mockRejectedValue(new ApiError("server", 409, "concept_decided"));
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.other"));

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("concept_decided"));
    expect(wrapper.get<HTMLInputElement>("[role=combobox]").element.value).toBe("Strom");
  });

  it("is said to be no longer possible where the decomposition was rejected meanwhile, the keyboard in the section", async () => {
    reading(readOf(), readOf({ decompositions: [decompositionOf("z1", { revision: 4, review_status: CV + "rev_rejected" })] }));
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k2", "Strom")]));
    vi.spyOn(api, "linkConcept").mockRejectedValue(new ApiError("server", 409, "holder_unfit"));
    const wrapper = await open();

    await choose(wrapper, t("interpretation.concepts.other"));

    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(status(wrapper)).toBe(t("interpretation.row.changed"));
    expect(document.activeElement).toBe(wrapper.get("h3").element);
  });

  it("asked for at another place takes the keyboard to its field again", async () => {
    reading(readOf());
    const wrapper = await open();
    await button(wrapper, t("interpretation.concepts.other"))[0]?.trigger("click");
    const add = button(wrapper, t("interpretation.concepts.add"))[0];

    (add?.element as HTMLElement).focus();
    await add?.trigger("click");

    expect(document.activeElement).toBe(wrapper.get("[role=combobox]").element);
  });

  it("says which one it replaces, and none where one is added", async () => {
    reading(readOf());
    const wrapper = await open();
    const asked = () => wrapper.get(`label[for="${wrapper.get("[role=combobox]").attributes("id")}"]`).text();

    await button(wrapper, t("interpretation.concepts.other"))[0]?.trigger("click");
    expect(asked()).toBe(t("interpretation.picker.contentInstead", { name: isolate("Spannung") }));

    await button(wrapper, t("interpretation.concepts.add"))[0]?.trigger("click");
    expect(asked()).toBe(t("interpretation.picker.content"));
  });

  it("let go leads the keyboard back to the button it was opened by", async () => {
    reading(readOf());
    const wrapper = await open();
    const opener = button(wrapper, t("interpretation.concepts.other"))[0];

    await opener?.trigger("click");
    expect(opener?.attributes("aria-expanded")).toBe("true");
    await wrapper.get("[role=combobox]").trigger("keydown", { key: "Escape" });
    await flushPromises();

    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(document.activeElement).toBe(opener?.element);
  });
});

describe("a concept proposed by its label", () => {
  const CONFIRMED = CV + "rev_confirmed";
  const REJECTED = CV + "rev_rejected";
  const HOLDER = { kind: "decomposition", id: "z1" };
  const byHand = { origin: CV + "orig_human", review_status: CONFIRMED, confidence: null };
  const spannung = (changes: Partial<ConceptLink> = {}) => linkOf("l1", conceptOf("k1", "Spannung"), changes);
  const withLinks = (...links: ConceptLink[]) => readOf({ decompositions: [decompositionOf("z1", { links })] });
  /** A concept as it is read by itself. */
  const conceptRead = (id: string, label: string, changes: Partial<api.Concept> = {}): api.Concept => ({
    ...conceptOf(id, label, { state: "confirmed" }),
    revision: 1, definition: null, granularity: null, origin: CV + "orig_human", iri: null, document_id: null, operator_iri: null,
    content: null, names: [], broader: [], merged_into: null, alignments: [], introductions: {}, labels: {}, ...changes,
  });
  const refused = (code: string, details = {}) => new ApiError("server", 409, code, undefined, details);

  /** Opens the picker by the button named `opener`, searches `label`, finds nothing, and proposes it. */
  async function propose(wrapper: VueWrapper, opener: string, label = "Strom"): Promise<void> {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([]));
    await button(wrapper, opener)[0]?.trigger("click");
    await wrapper.get("[role=combobox]").setValue(label);
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
    await again(wrapper, label);
  }
  async function again(wrapper: VueWrapper, label = "Strom"): Promise<void> {
    const own = button(wrapper, t("interpretation.picker.propose", { label: isolate(label) }))[0];
    own?.element.focus();
    await own?.trigger("click");
    await flushPromises();
  }
  const typed = (wrapper: VueWrapper) => wrapper.get<HTMLInputElement>("[role=combobox]").element.value;

  it("is linked at once, said to be a proposal still, the keyboard at the new link", async () => {
    reading(withLinks(spannung()), withLinks(spannung(), linkOf("l2", conceptOf("k2", "Strom", { qualifier: "Gewässer" }), byHand)));
    const sent = vi.spyOn(api, "proposeConcept").mockResolvedValue({ id: "l2" });
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.add"), "Strom (Gewässer)");

    expect(sent.mock.calls).toEqual([["d1", HOLDER, "Strom (Gewässer)", null]]);
    expect(status(wrapper)).toBe(
      `${t("interpretation.concepts.linked", { name: isolate("Strom (Gewässer)") })} ${t("interpretation.concepts.asProposal")}`,
    );
    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(document.activeElement?.textContent).toContain("Strom (Gewässer)");
  });

  it("is said by the name of the concept there was, in place of the one replaced", async () => {
    const strom = linkOf("l2", conceptOf("k2", "Elektrischer Strom", { state: "confirmed" }), byHand);
    reading(withLinks(spannung()), withLinks(spannung({ review_status: REJECTED, revision: 2 }), strom));
    const sent = vi.spyOn(api, "proposeConcept").mockResolvedValue({ id: "l2" });
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.other"));

    expect(sent.mock.calls).toEqual([["d1", HOLDER, "Strom", { id: "l1", revision: 1 }]]);
    const [name, was] = [isolate("Elektrischer Strom"), isolate("Spannung")];
    expect(status(wrapper)).toBe(`${t("interpretation.concepts.linkedInstead", { name, was })} ${t("interpretation.concepts.asConfirmed")}`);
  });

  it("names no concept in the other's place where the label was that one's own", async () => {
    reading(withLinks(spannung()), withLinks(spannung({ ...byHand, revision: 2 })));
    vi.spyOn(api, "proposeConcept").mockResolvedValue({ id: "l1" });
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.other"), "spannung");

    expect(status(wrapper)).toContain(t("interpretation.concepts.linked", { name: isolate("Spannung") }));
  });

  it("is said without a name where the row could not be read again", async () => {
    vi.spyOn(api, "getStatementInterpretation").mockResolvedValueOnce(readOf()).mockRejectedValue(new ApiError("network", 0));
    vi.spyOn(api, "proposeConcept").mockResolvedValue({ id: "l2" });
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.add"));

    expect(status(wrapper)).toBe(t("interpretation.concepts.linkedUnread", { label: isolate("Strom") }));
  });

  it("keeps the words where several concepts have the name", async () => {
    reading(readOf(), withLinks(spannung(), linkOf("l2", conceptOf("k7", "Strom", { qualifier: "Elektrik", state: "confirmed" }), byHand)));
    vi.spyOn(api, "proposeConcept").mockRejectedValue(refused("label_taken", { concepts: ["k7", "k8", "k9", "k10"] }));
    vi.spyOn(api, "getConcept").mockImplementation((id) =>
      id === "k9"
        ? Promise.reject(new ApiError("server", 404, "no_concept"))
        : Promise.resolve(
            id === "k7"
              ? conceptRead(id, "Strom", { qualifier: "Elektrik", broader: [conceptOf("k0", "Physik")] })
              : conceptRead(id, "Fluss", { state: id === "k8" ? "proposed" : "merged", document_id: "d1" }),
          ),
    );
    const linked = vi.spyOn(api, "linkConcept").mockResolvedValue({ id: "l2" });
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.add"));

    expect(typed(wrapper)).toBe("Strom");
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("label_taken"));
    const options = wrapper.findAll("[role=option]");
    expect(options.map((one) => one.get("bdi").text())).toEqual(["Strom (Elektrik)", "Fluss"]);
    expect(options[0]?.text()).toContain("gehört zu: Physik");
    expect(options[1]?.text()).toContain(t("interpretation.picker.proposal"));
    // the search found none of them: they are chosen all the same
    await options[0]?.trigger("click");
    await flushPromises();
    expect(linked).toHaveBeenCalledWith("d1", HOLDER, "k7", null);
    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
  });

  it("is not known to be linked where the answer was lost, and is tried again without harm", async () => {
    const read = reading(readOf(), withLinks(spannung(), linkOf("l2", conceptOf("k2", "Strom"), byHand)));
    const sent = vi.spyOn(api, "proposeConcept").mockRejectedValueOnce(new ApiError("network", 0)).mockResolvedValue({ id: "l2" });
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.add"));

    expect(wrapper.get("[role=alert]").text()).toBe(t("interpretation.concepts.linkUnknown.noAnswer", { name: isolate("Strom") }));
    expect(wrapper.text()).not.toContain(t("interpretation.concepts.linkFailed", { name: isolate("Strom") }));
    expect(typed(wrapper)).toBe("Strom");
    expect(read).toHaveBeenCalledTimes(1);

    await again(wrapper);
    expect(sent).toHaveBeenCalledTimes(2);
    expect(status(wrapper)).toContain(t("interpretation.concepts.linked", { name: isolate("Strom") }));
  });

  it("reads again where the link to replace was changed, as by a try whose answer was lost", async () => {
    const strom = linkOf("l2", conceptOf("k2", "Strom"), byHand);
    const read = reading(readOf(), withLinks(spannung({ review_status: REJECTED, revision: 2 }), strom));
    vi.spyOn(api, "proposeConcept").mockRejectedValue(refused("stale_revision", { stale: [{ kind: "concept_link", id: "l1", current: 2 }] }));
    const linked = vi.spyOn(api, "linkConcept");
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.other"));

    expect(read).toHaveBeenCalledTimes(2);
    expect(linked).not.toHaveBeenCalled();
    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.row.changed"));
    expect(typed(wrapper)).toBe("Strom");
    expect(wrapper.findAll(".concept-links__item")).toHaveLength(2);
  });

  it("names a concept turned down here before: its link is taken up again, as the one chosen from the list", async () => {
    const strom = (changes: Partial<ConceptLink>) => linkOf("l2", conceptOf("k2", "Strom"), { revision: 7, ...changes });
    reading(withLinks(spannung(), strom({ review_status: REJECTED })), withLinks(spannung({ review_status: REJECTED }), strom({ ...byHand, revision: 8 })));
    // not changed meanwhile: it stands as shown, and is in the way
    vi.spyOn(api, "proposeConcept").mockRejectedValue(refused("stale_revision", { stale: [{ kind: "concept_link", id: "l2", current: 7 }] }));
    const linked = vi.spyOn(api, "linkConcept").mockResolvedValue({ id: "l2" });
    const reviewed = vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [] });
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.other"));

    expect(linked.mock.calls).toEqual([["d1", HOLDER, "k2", { id: "l2", revision: 7 }]]);
    expect(reviewed.mock.calls).toEqual([["d1", "rejected", [{ kind: "concept_link", id: "l1", revision: 1 }]]]);
    expect(status(wrapper)).toBe(t("interpretation.concepts.chosenInstead", { name: isolate("Strom"), was: isolate("Spannung") }));
  });

  it("is not known either where the answer was lost on that way", async () => {
    reading(withLinks(spannung(), linkOf("l2", conceptOf("k2", "Strom"), { revision: 7, review_status: REJECTED })));
    vi.spyOn(api, "proposeConcept").mockRejectedValue(refused("stale_revision", { stale: [{ kind: "concept_link", id: "l2", current: 7 }] }));
    vi.spyOn(api, "linkConcept").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.add"));

    expect(wrapper.get("[role=alert]").text()).toBe(t("interpretation.concepts.linkUnknown.noAnswer", { name: isolate("Strom") }));
  });

  it("reads again where the concept of the link in the way was merged meanwhile, which nobody rejected", async () => {
    const strom = (id: string, label: string) => linkOf("l2", conceptOf(id, label), { revision: 7, review_status: REJECTED });
    const read = reading(withLinks(spannung(), strom("k2", "Strom")), withLinks(spannung(), strom("k5", "Elektrischer Strom")));
    vi.spyOn(api, "proposeConcept").mockRejectedValue(refused("stale_revision", { stale: [{ kind: "concept_link", id: "l2", current: 7 }] }));
    const linked = vi.spyOn(api, "linkConcept").mockRejectedValueOnce(refused("concept_decided", { concept_id: "k2", state: "merged" })).mockResolvedValue({ id: "l2" });
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.add"));

    expect(read).toHaveBeenCalledTimes(2);
    expect(wrapper.get("[role=alert]").text()).toBe(t("interpretation.row.changed"));
    expect(typed(wrapper)).toBe("Strom");
    await again(wrapper);
    expect(linked).toHaveBeenLastCalledWith("d1", HOLDER, "k5", { id: "l2", revision: 7 });
    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
  });

  it.each([
    ["a label the editors rejected", refused("concept_decided", { concept_id: "k2", state: "rejected" }), () => t("interpretation.concepts.labelRejected")],
    ["signs that are no label", refused("invalid_field", { field: "label", problem: "required" }), () => t("interpretation.concepts.noLabel")],
    ["a label too long", refused("invalid_field", { field: "label", problem: "too_long" }), () => t("documents.tree.problems.too_long")],
  ])("says what is wrong with %s, beside what was typed", async (_, error, words) => {
    reading(readOf());
    vi.spyOn(api, "proposeConcept").mockRejectedValue(error);
    const wrapper = await open();

    await propose(wrapper, t("interpretation.concepts.add"));

    expect(wrapper.get("[role=alert]").text()).toBe(`${t("interpretation.concepts.linkFailed", { name: isolate("Strom") })} ${words()}`);
    expect(typed(wrapper)).toBe("Strom");
  });

  it("is sent once however often it is asked for", async () => {
    reading(readOf());
    const sent = vi.spyOn(api, "proposeConcept").mockReturnValue(deferred<{ id: string }>().promise);
    const wrapper = await open();
    await propose(wrapper, t("interpretation.concepts.add"));

    // past the picker's own guard
    wrapper.getComponent(ConceptPicker).vm.$emit("propose", "Strom");
    await flushPromises();

    expect(sent).toHaveBeenCalledTimes(1);
  });

  it("that is not known to be linked after another row was chosen is told with the row's name", async () => {
    reading(readOf());
    const answer = deferred<{ id: string }>();
    vi.spyOn(api, "proposeConcept").mockReturnValue(answer.promise);
    const wrapper = await open();
    await propose(wrapper, t("interpretation.concepts.add"));

    wrapper.unmount();
    shown = null;
    answer.reject(new ApiError("network", 0));
    await flushPromises();

    expect(late.mock.calls.map(([words]) => words)).toEqual([expect.stringContaining(t("interpretation.concepts.linkUnknown.noAnswer", { name: isolate("Strom") }))]);
    expect(late.mock.calls[0]?.[0]).toContain("Aussage s1");
  });
});

describe("an answer that comes late", () => {
  const byHand = { origin: CV + "orig_human", review_status: CV + "rev_confirmed", confidence: null };
  const links = (...more: ConceptLink[]) => [linkOf("l1", conceptOf("k1", "Spannung")), ...more];
  const before = () => readOf({ decompositions: [decompositionOf("z1"), decompositionOf("z2", { action_text: "berechnen", links: [] })] });
  const after = () =>
    readOf({
      decompositions: [
        decompositionOf("z1", { links: links(linkOf("l2", conceptOf("k2", "Strom"), byHand)) }),
        decompositionOf("z2", { action_text: "berechnen", links: [] }),
      ],
    });
  const field = (wrapper: VueWrapper) => wrapper.get<HTMLInputElement>("[role=combobox]");
  const TAKEN = new ApiError("server", 409, "label_taken", undefined, { concepts: ["k7"] });

  /** Asks for "Strom" under "Konzept hinzufügen", by the list or by its label; its answer is still to come. */
  async function asked(way: "link" | "propose") {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const answer = deferred<{ id: string }>();
    vi.spyOn(api, "linkConcept").mockReturnValue(answer.promise);
    vi.spyOn(api, "proposeConcept").mockReturnValue(answer.promise);
    vi.spyOn(api, "getConcept").mockImplementation((id) => Promise.resolve({ ...conceptOf(id, "Strom", { state: "confirmed" }), broader: [] } as unknown as api.Concept));
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k2", "Strom")]));
    reading(before(), after());
    const wrapper = await open();
    await button(wrapper, t("interpretation.concepts.add"))[0]?.trigger("click");
    await type(wrapper, "Strom");
    const taken = way === "link" ? wrapper.get("[role=option]") : button(wrapper, t("interpretation.picker.propose", { label: isolate("Strom") }))[0];
    await taken?.trigger("click");
    return { wrapper, answer };
  }
  async function type(wrapper: VueWrapper, words: string): Promise<void> {
    await field(wrapper).setValue(words);
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
  }

  it("does not offer what a label may mean in a picker opened since, for another link", async () => {
    const { wrapper, answer } = await asked("propose");
    await button(wrapper, t("interpretation.concepts.other"))[0]?.trigger("click");

    answer.reject(TAKEN);
    await flushPromises();

    expect(wrapper.findAll("[role=option]")).toHaveLength(0);
    expect(wrapper.getComponent(ConceptPicker).find("[role=alert]").exists()).toBe(false);
    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.concepts.linkFailed", { name: isolate("Strom") }));
  });

  it.each(["link", "propose"] as const)("refused, is told apart from a picker opened since, by its name: %s", async (way) => {
    const { wrapper, answer } = await asked(way);
    await button(wrapper, t("interpretation.concepts.other"))[0]?.trigger("click");
    await type(wrapper, "Leistung");

    answer.reject(new ApiError("server", 409, "concept_decided", undefined, { concept_id: "k2", state: "rejected" }));
    await flushPromises();

    expect(wrapper.getComponent(ConceptPicker).find("[role=alert]").exists()).toBe(false);
    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.concepts.linkFailed", { name: isolate("Strom") }));
    expect(field(wrapper).element.value).toBe("Leistung");
  });

  it.each(["link", "propose"] as const)("leaves a picker opened since, and what was typed there: %s", async (way) => {
    const { wrapper, answer } = await asked(way);
    await button(wrapper, t("interpretation.concepts.other"))[0]?.trigger("click");
    await type(wrapper, "Leistung");

    answer.resolve({ id: "l2" });
    await flushPromises();

    expect(field(wrapper).element.value).toBe("Leistung");
    expect(document.activeElement).toBe(field(wrapper).element);
    expect(status(wrapper)).toContain(isolate("Strom"));
  });

  it.each(["link", "propose"] as const)("closes its picker, but takes the keyboard from no other place: %s", async (way) => {
    const { wrapper, answer } = await asked(way);
    await button(wrapper, t("interpretation.concepts.add"))[1]?.trigger("click");
    const [, other] = wrapper.findAll<HTMLInputElement>("[role=combobox]");
    expect(document.activeElement).toBe(other?.element);

    answer.resolve({ id: "l2" });
    await flushPromises();

    expect(wrapper.findAll("[role=combobox]")).toHaveLength(1);
    expect(document.activeElement).toBe(other?.element);
  });

  it("names the label it is about where other words were typed since, which nothing was asked of", async () => {
    const { wrapper, answer } = await asked("propose");
    await type(wrapper, "Stromkreis");

    answer.reject(TAKEN);
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.concepts.linkFailed", { name: isolate("Strom") }));
    expect(field(wrapper).element.value).toBe("Stromkreis");
    expect(wrapper.findAll("[role=option]").map((one) => one.text())).toEqual(["Strom"]);
    expect(wrapper.getComponent(ConceptPicker).get("[role=status]").text()).toBe(t("interpretation.picker.found", { count: 1 }));
  });

  it.each([
    ["link", new ApiError("network", 0), "noAnswer"],
    ["link", new ApiError("server", 502), "serverError"],
    ["propose", new ApiError("network", 0), "noAnswer"],
    ["propose", new ApiError("server", 502), "serverError"],
  ] as const)("or not at all leaves it unknown whether it was linked, here and from another row: %s, %s", async (way, error, why) => {
    const words = t(`interpretation.concepts.linkUnknown.${why}`, { name: isolate("Strom") });
    const here = await asked(way);
    here.answer.reject(error);
    await flushPromises();
    expect(here.wrapper.get("[role=alert]").text()).toBe(words);
    here.wrapper.unmount();

    const { wrapper, answer } = await asked(way);
    wrapper.unmount();
    shown = null;
    answer.reject(error);
    await flushPromises();
    expect(late.mock.calls).toEqual([[expect.stringContaining(words)]]);
  });
});

describe("a link to a concept the editors rejected", () => {
  const dismissed = (id: string) => linkOf(id, conceptOf("k9", "Strom", { state: "rejected" }));

  it("is not confirmed with the rest: another is to be chosen, and it says so", async () => {
    const review = vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [] });
    reading(readOf({ decompositions: [decompositionOf("z1", { links: [linkOf("l1", conceptOf("k1", "Spannung")), dismissed("l2")] })] }));
    const wrapper = await open();

    const [kept, rejected] = wrapper.findAll(".concept-links__item");
    expect(rejected.text()).toContain(t("interpretation.concepts.rejected"));
    expect(kept.text()).not.toContain(t("interpretation.concepts.rejected"));
    // confirmed it would say nothing: it is turned down, or another chosen
    expect(rejected.findAll("[role=group] button").map((one) => one.text())).toEqual(["Vorgeschlagen", "Verworfen"]);
    expect(rejected.text()).toContain(t("interpretation.concepts.other"));
    expect(kept.findAll("[role=group] button")).toHaveLength(3);
    await button(wrapper, t("interpretation.row.confirmAll"))[0].trigger("click");
    await flushPromises();
    expect(review.mock.calls[0][2].map(({ id }) => id)).toEqual(["z1", "l1"]);
    const found = await violations(wrapper.html());
    expect(found, describeViolations(found)).toEqual([]);
  });

  it("is not told to fit still where it is outdated, nor what is turned down already", async () => {
    const links = [{ ...dismissed("l1"), stale: true }, { ...dismissed("l2"), review_status: CV + "rev_rejected" }];
    vi.spyOn(api, "getNodeInterpretation").mockImplementation(() => Promise.resolve({ node_id: "a", links }));
    const wrapper = await open(NODE);

    const [outdated, turnedDown] = wrapper.findAll(".concept-links__item");
    expect(outdated.text()).toContain(t("interpretation.concepts.rejected"));
    expect(outdated.text()).not.toContain(t("interpretation.row.staleLink"));
    expect(turnedDown.text()).not.toContain(t("interpretation.concepts.rejected"));
  });
});

describe("a node's concepts", () => {
  it("are read, reviewed and chosen as a statement's, by the node", async () => {
    const read = vi.spyOn(api, "getNodeInterpretation").mockImplementation(() =>
      Promise.resolve({ node_id: "a", links: [linkOf("l1", conceptOf("k1", "Optik"), { stale: true, mention_text: "Optik" })] }),
    );
    const wrapper = await open(NODE);

    expect(read).toHaveBeenCalledWith("d1", "a");
    expect(wrapper.text()).toContain(t("interpretation.concepts.mention", { words: isolate("Optik") }));
    // outdated, it is chosen anew where it still fits
    expect(wrapper.text()).toContain(t("interpretation.row.staleLink"));
    expect(button(wrapper, t("interpretation.concepts.other"))).toHaveLength(1);
    // turned down, not confirmed as it is
    expect(toggles(wrapper, "Optik").map((one) => one.text())).toEqual(["Vorgeschlagen", "Verworfen"]);
    const found = await violations(wrapper.html());
    expect(found, describeViolations(found)).toEqual([]);
  });

  it("say where there is none yet, with a way to add one", async () => {
    vi.spyOn(api, "getNodeInterpretation").mockImplementation(() => Promise.resolve({ node_id: "a", links: [] }));
    const wrapper = await open(NODE);

    expect(wrapper.text()).toContain(t("interpretation.row.none.node"));
    expect(button(wrapper, t("interpretation.concepts.add"))).toHaveLength(1);
  });
});

describe("an area a node lies in", () => {
  const areaOf = (changes: Partial<ConceptLink> = {}, state: ConceptLink["concept"]["state"] = "proposed") =>
    linkOf("l1", conceptOf("k1", "Urteilskompetenz", { concept_class: "area", state }), { relation: "inArea", ...changes });
  const reads = (...links: ConceptLink[]) =>
    vi.spyOn(api, "getNodeInterpretation").mockImplementation(() => Promise.resolve({ node_id: "a", links: structuredClone(links) }));

  it("is named as one, reviewed, and confirmed with the rest, but not chosen anew: the search has contents alone", async () => {
    reads(areaOf(), linkOf("l2", conceptOf("k2", "Strom")));
    const sent = vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [] });
    const wrapper = await open(NODE);

    const [area, content] = wrapper.findAll(".concept-links__item");
    expect(area?.text()).toContain("Bereich, Vorschlag aus diesem Dokument");
    expect(area?.text()).not.toContain(t("interpretation.concepts.other"));
    expect(content?.text()).toContain(t("interpretation.concepts.other"));
    expect(toggles(wrapper, "Urteilskompetenz")).not.toEqual([]);
    expect(await violations(wrapper.html())).toEqual([]);

    await button(wrapper, t("interpretation.row.confirmAll"))[0]?.trigger("click");
    await flushPromises();
    expect(sent.mock.calls[0]?.[2]).toEqual([
      { kind: "concept_link", id: "l1", revision: 1 },
      { kind: "concept_link", id: "l2", revision: 1 },
    ]);
  });

  it("rejected by the editors, or of another title, asks for no other choice", async () => {
    reads(areaOf({}, "rejected"), areaOf({ id: "l3", stale: true }));
    const wrapper = await open(NODE);

    expect(wrapper.text()).toContain(t("interpretation.concepts.rejectedArea"));
    expect(wrapper.text()).toContain(t("interpretation.row.stale"));
    expect(wrapper.text()).not.toContain(t("interpretation.concepts.rejected"));
    expect(wrapper.text()).not.toContain(t("interpretation.row.staleLink"));
  });
});

describe("a node without a title", () => {
  it("is offered no concept", async () => {
    vi.spyOn(api, "getNodeInterpretation").mockImplementation(() => Promise.resolve({ node_id: "a", links: [] }));
    const untitled = rowsOf([node_("a", { fields: { original_title: null, code: "1" } })]).get("node:a") as Row;

    expect(acts(await open(untitled))).toHaveLength(0);
  });
});

describe("the section of a row", () => {
  it("says that it loads, that it failed, and brings it with a retry", async () => {
    const answer = deferred<StatementInterpretation>();
    const read = vi.spyOn(api, "getStatementInterpretation").mockReturnValueOnce(answer.promise);
    const wrapper = await open();
    expect(wrapper.text()).toContain(t("interpretation.row.loading"));

    answer.reject(new ApiError("network", 0));
    await flushPromises();
    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.row.loadFailed"));
    read.mockImplementation(() => Promise.resolve(readOf()));
    await wrapper.get("[role=alert] button").trigger("click");
    await flushPromises();
    expect(wrapper.find("dl").exists()).toBe(true);
  });

  it("says that there is none yet", async () => {
    reading(readOf({ decompositions: [] }));

    const wrapper = await open();
    expect(wrapper.text()).toContain(t("interpretation.row.none.statement"));
    // a concept is linked to it by hand all the same
    expect(button(wrapper, t("interpretation.concepts.add"))).toHaveLength(1);
  });

  it("only says so where the content is no longer the reader's", async () => {
    vi.spyOn(api, "getStatementInterpretation").mockRejectedValue(new ApiError("forbidden", 403, "file_hidden"));
    const wrapper = await open();

    expect(wrapper.text()).toContain(refusalText("file_hidden"));
    expect(acts(wrapper)).toHaveLength(0);
  });

  it("is reviewed where the document is closed to change, and says why", async () => {
    reading(readOf());
    const wrapper = await open(STATEMENT, false);

    expect(wrapper.text()).toContain(t("interpretation.row.beside"));
    expect(toggles(wrapper, "messen")).toHaveLength(3);
  });

  it("reads again once the tree is read again: the wording may have changed", async () => {
    const read = reading(readOf(), readOf({ decompositions: [decompositionOf("z1", { stale: true })] }));
    const wrapper = await open();

    await wrapper.setProps({ row: rows(2).get("statement:s1") as Row });
    await flushPromises();

    expect(read).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain("Überholt");
  });

  it("offers nothing to add at a rejected row", async () => {
    reading(readOf({ decompositions: [] }));
    const rejected = rowsOf([node_("a", { statements: [statement_("s1", { review_status: CV + "rev_rejected" })] })]).get("statement:s1") as Row;

    expect(acts(await open(rejected))).toHaveLength(0);
  });
});

describe("the interpretation on a narrow screen", () => {
  // jsdom lays nothing out: the rules are read, as in narrow-screens.test.ts (SC 1.4.10)
  const rule = (file: string, selector: string) =>
    cssRules(stylesOf(readFileSync(join(SRC, "components", file), "utf8")))
      .filter(({ selectors }) => selectors.includes(selector))
      .map(({ body }) => body)
      .join(";");

  it("lets its texts break anywhere and its marks wrap rather than widen the page", () => {
    expect(rule("ConceptLinks.vue", ".concept-links__item")).toMatch(/overflow-wrap:\s*anywhere/);
    expect(rule("SearchPicker.vue", ".search-picker__list li")).toMatch(/overflow-wrap:\s*anywhere/);
    // its label and its refusal name a concept, however long
    expect(rule("SearchPicker.vue", ".search-picker")).toMatch(/overflow-wrap:\s*anywhere/);
    // a button's label keeps to one line else, and this one holds what was typed
    expect(rule("ConceptPicker.vue", ".concept-picker__propose")).toMatch(/white-space:\s*normal;\s*overflow-wrap:\s*anywhere/);
    expect(rule("StatementDecompositions.vue", ".decompositions__item")).toMatch(/overflow-wrap:\s*anywhere/);
    expect(rule("InterpretationMarks.vue", ".marks")).toMatch(/flex-wrap:\s*wrap/);
    // the shared pill keeps to one line; a sentence in it has to wrap
    expect(rule("InterpretationMarks.vue", ".marks__badge")).toMatch(/white-space:\s*normal/);
  });
});
