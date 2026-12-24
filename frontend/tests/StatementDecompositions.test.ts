import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type StatementInterpretation } from "@/api";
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

async function open(row = STATEMENT, editable = true): Promise<VueWrapper> {
  shown = mount(RowInterpretation, { props: { row, documentId: "d1", editable }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const status = (wrapper: VueWrapper) => wrapper.get("[data-test=row-interpretation-status]").text();
const button = (wrapper: VueWrapper, label: string) => wrapper.findAll("button").filter((one) => one.text() === label);
/** The toggles that set the review status of what is named `name`. */
function toggles(wrapper: VueWrapper, name: string) {
  const label = t("interpretation.row.review", { name: isolate(name) });
  const group = wrapper.findAll("[role=group]").find((one) => document.getElementById(one.attributes("aria-labelledby") ?? "")?.textContent === label);
  return group?.findAll("button") ?? [];
}

beforeEach(() => vi.restoreAllMocks());

afterEach(() => {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
  document.body.innerHTML = "";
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
    // nothing to decide on: the next run replaces it
    expect(wrapper.findAll("button")).toHaveLength(0);
  });

  it("offers to take back the decision that keeps an outdated one", async () => {
    reading(
      readOf({ decompositions: [decompositionOf("z1", { stale: true, review_status: CV + "rev_confirmed", links: [] })] }),
      readOf({ decompositions: [decompositionOf("z1", { stale: true, links: [] })] }),
    );
    const sent = vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [{ id: "z1", revision: 4 }] });
    const wrapper = await open();
    expect(wrapper.text()).toContain(t("interpretation.row.staleDecided"));
    expect(toggles(wrapper, "messen").map((one) => one.text())).toEqual(["Vorgeschlagen", "Bestätigt"]);

    toggles(wrapper, "messen")[0]?.element.focus();
    await toggles(wrapper, "messen")[0]?.trigger("click");
    await flushPromises();

    expect(sent).toHaveBeenCalledWith("d1", "proposed", [{ kind: "decomposition", id: "z1", revision: 3 }]);
    // its toggles went with the decision: the keyboard stays in the section
    expect(document.activeElement).toBe(wrapper.get("h3").element);
  });

  it("says that no run replaces an outdated one a person chose a concept for", async () => {
    reading(readOf({ decompositions: [decompositionOf("z1", { stale: true, links: [linkOf("l1", conceptOf("k1", "Spannung"), { stale: true, origin: CV + "orig_human", review_status: CV + "rev_confirmed" })] })] }));

    expect((await open()).text()).toContain(t("interpretation.row.staleKept"));
  });

  it("only reads what applies no more, saying so", async () => {
    reading(readOf({ decompositions: [decompositionOf("z1", { applies: false, links: [] })] }));
    const wrapper = await open();

    expect(wrapper.text()).toContain(t("interpretation.row.notApplies"));
    expect(wrapper.findAll("button")).toHaveLength(0);
  });

  it("shows texts of the document as text, never as markup", async () => {
    reading(readOf({ decompositions: [decompositionOf("z1", { action_text: "<img src=x>", links: [linkOf("l1", conceptOf("k1", "<b>x</b>", { language: "en" }))] })] }));
    const wrapper = await open();

    expect(wrapper.find("img").exists()).toBe(false);
    expect(wrapper.find("b").exists()).toBe(false);
    expect(wrapper.get("[lang=en]").text()).toBe("<b>x</b>");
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

    await toggles(wrapper, "Spannung")[2]?.trigger("click");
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

  it("offers no concept to choose at a rejected decomposition", async () => {
    reading(readOf({ decompositions: [decompositionOf("z1", { review_status: CV + "rev_rejected" })] }));
    const wrapper = await open();

    expect(toggles(wrapper, "messen")).toHaveLength(3);
    expect(toggles(wrapper, "Spannung")).toHaveLength(0);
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
    expect(status(wrapper)).toBe(t("interpretation.concepts.chosen", { name: isolate("Strom") }));
    expect(document.activeElement?.textContent).toContain("Strom");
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
    expect(wrapper.findAll("button")).toHaveLength(0);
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

    expect((await open(rejected)).findAll("button")).toHaveLength(0);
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
    expect(rule("ConceptPicker.vue", ".concept-picker__list li")).toMatch(/overflow-wrap:\s*anywhere/);
    expect(rule("StatementDecompositions.vue", ".decompositions__item")).toMatch(/overflow-wrap:\s*anywhere/);
    expect(rule("InterpretationMarks.vue", ".marks")).toMatch(/flex-wrap:\s*wrap/);
    // the shared pill keeps to one line; a sentence in it has to wrap
    expect(rule("InterpretationMarks.vue", ".marks__badge")).toMatch(/white-space:\s*normal/);
  });
});
