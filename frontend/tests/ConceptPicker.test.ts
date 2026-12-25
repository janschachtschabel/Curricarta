import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type ConceptHit } from "@/api";
import { isolate } from "@/bidi";
import ConceptPicker from "@/components/ConceptPicker.vue";
import { t } from "@/i18n/de";

import { describeViolations, violations } from "./axe";
import { hitOf } from "./interpretationFixtures";
import { deferred } from "./registerEntries";

let shown: VueWrapper | null = null;

const HITS = () => [
  hitOf("k1", "Spannung", { qualifier: "Elektrik", broader: "Elektrizitätslehre" }),
  hitOf("k2", "Spannungsbogen", { confirmed: false }),
];

function picker(props: Record<string, unknown> = {}): VueWrapper {
  shown = mount(ConceptPicker, { props: { documentId: "d1", conceptClass: "content", busy: false, problem: null, ...props }, attachTo: document.body });
  return shown;
}

const input = (wrapper: VueWrapper) => wrapper.get<HTMLInputElement>("[role=combobox]");
const options = (wrapper: VueWrapper) => wrapper.findAll("[role=option]");
const active = (wrapper: VueWrapper) => document.getElementById(input(wrapper).attributes("aria-activedescendant") ?? "")?.textContent ?? null;

/** The button that proposes `label`. */
const proposing = (wrapper: VueWrapper, label: string) =>
  wrapper.findAll("button").find((one) => one.text() === t("interpretation.picker.propose", { label: isolate(label) }));

/** Types `words` and lets the wait after typing pass. */
async function type(wrapper: VueWrapper, words: string): Promise<void> {
  await input(wrapper).setValue(words);
  await vi.advanceTimersByTimeAsync(300);
  await flushPromises();
}

beforeEach(() => {
  vi.restoreAllMocks();
  // flushPromises runs on setImmediate, left real
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
  document.body.innerHTML = "";
});

describe("a concept to choose", () => {
  it("keeps the picker usable by keyboard and tells how many concepts were found", async () => {
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve(HITS()));
    const wrapper = picker();
    expect(document.activeElement).toBe(input(wrapper).element);
    expect(input(wrapper).attributes("aria-expanded")).toBe("false");

    await type(wrapper, "Spann");

    expect(wrapper.get("[role=status]").text()).toBe("2 Konzepte gefunden.");
    expect(input(wrapper).attributes()).toMatchObject({ "aria-expanded": "true", "aria-autocomplete": "list" });
    expect(document.getElementById(input(wrapper).attributes("aria-controls") ?? "")?.getAttribute("role")).toBe("listbox");
    expect(active(wrapper)).toBeNull();

    await input(wrapper).trigger("keydown", { key: "ArrowDown" });
    expect(active(wrapper)).toContain("Spannung (Elektrik)");
    await input(wrapper).trigger("keydown", { key: "ArrowDown" });
    expect(active(wrapper)).toContain("Spannungsbogen");
    expect(options(wrapper).map((one) => one.attributes("aria-selected"))).toEqual(["false", "true"]);
    await input(wrapper).trigger("keydown", { key: "ArrowDown" });
    expect(active(wrapper)).toContain("Spannung (Elektrik)");
    await input(wrapper).trigger("keydown", { key: "ArrowUp" });
    await input(wrapper).trigger("keydown", { key: "Enter" });

    expect(wrapper.emitted("choose")).toEqual([[expect.objectContaining({ id: "k2" })]]);
    // the keyboard never left the field
    expect(document.activeElement).toBe(input(wrapper).element);
  });

  it("closes the list with Escape first, and lets the choice go with the next", async () => {
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve(HITS()));
    const wrapper = picker();
    await type(wrapper, "Spann");

    await input(wrapper).trigger("keydown", { key: "Escape" });
    expect(input(wrapper).attributes("aria-expanded")).toBe("false");
    expect(wrapper.emitted("cancel")).toBeUndefined();
    expect(input(wrapper).element.value).toBe("Spann");
    // an arrow opens it again, without another question
    await input(wrapper).trigger("keydown", { key: "ArrowDown" });
    expect(input(wrapper).attributes("aria-expanded")).toBe("true");
    expect(api.findConcepts).toHaveBeenCalledTimes(1);

    await input(wrapper).trigger("keydown", { key: "Escape" });
    await input(wrapper).trigger("keydown", { key: "Escape" });
    expect(wrapper.emitted("cancel")).toHaveLength(1);
  });

  it("says where a concept belongs, and which are only proposals of the document, in words", async () => {
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve(HITS()));
    const wrapper = picker();
    await type(wrapper, "Spann");

    expect(options(wrapper)[0]?.text()).toContain("gehört zu: Elektrizitätslehre");
    expect(options(wrapper)[0]?.text()).not.toContain(t("interpretation.picker.proposal"));
    expect(options(wrapper)[1]?.text()).toContain(t("interpretation.picker.proposal"));
    vi.useRealTimers(); // axe waits by them
    const found = await violations(wrapper.html());
    expect(found, describeViolations(found)).toEqual([]);
  });

  it("waits until the typing rests, then asks once, for the class wanted with the document's proposals", async () => {
    const asked = vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([]));
    const wrapper = picker({ conceptClass: "competency" });

    await input(wrapper).setValue("Sp");
    await vi.advanceTimersByTimeAsync(200);
    await input(wrapper).setValue(" Spann ");
    await vi.advanceTimersByTimeAsync(299);
    expect(asked).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);

    expect(asked.mock.calls).toEqual([["Spann", { documentId: "d1", conceptClass: "competency", limit: 20 }]]);
  });

  it("drops an answer that a later question overtook, and all once the field is empty", async () => {
    const answers = [deferred<ConceptHit[]>(), deferred<ConceptHit[]>(), deferred<ConceptHit[]>()];
    let next = 0;
    vi.spyOn(api, "findConcepts").mockImplementation(() => answers[next++]?.promise ?? Promise.resolve([]));
    const wrapper = picker();
    await type(wrapper, "Sp");
    await type(wrapper, "Spannung");

    answers[1]?.resolve([hitOf("k1", "Spannung")]);
    await flushPromises();
    answers[0]?.resolve([hitOf("k9", "Spektrum")]);
    await flushPromises();
    expect(options(wrapper).map((one) => one.text())).toEqual(["Spannung"]);

    await type(wrapper, "Strom");
    await type(wrapper, "");
    answers[2]?.resolve([hitOf("k3", "Strom")]);
    await flushPromises();
    expect(options(wrapper)).toHaveLength(0);
    expect(wrapper.get("[role=status]").text()).toBe("");
  });

  it("says that nothing was found, that there is more than the list holds, and that a search failed", async () => {
    const asked = vi.spyOn(api, "findConcepts").mockResolvedValueOnce([]);
    const wrapper = picker();
    await type(wrapper, "Qwertz");
    expect(wrapper.get("[role=status]").text()).toBe(t("interpretation.picker.foundNoneYet"));
    expect(input(wrapper).attributes("aria-expanded")).toBe("false");

    asked.mockResolvedValueOnce(Array.from({ length: 20 }, (_, at) => hitOf(`k${at}`, `Wort ${at}`)));
    await type(wrapper, "Wort");
    expect(wrapper.get("[role=status]").text()).toBe(t("interpretation.picker.foundMost", { count: 20 }));

    asked.mockRejectedValueOnce(new ApiError("network", 0));
    await type(wrapper, "Wort 1");
    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.picker.failed"));
    expect(options(wrapper)).toHaveLength(0);
    expect(input(wrapper).element.value).toBe("Wort 1");
  });

  it("takes a click, and shows a label as text, in the language it is in", async () => {
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([hitOf("k1", "<b>voltage</b>", { language: "en" }), hitOf("k2", "Spannung")]));
    const wrapper = picker();
    await type(wrapper, "volt");

    expect(options(wrapper)[0]?.find("b").exists()).toBe(false);
    expect(options(wrapper)[0]?.get("[lang=en]").text()).toBe("<b>voltage</b>");
    // German as the page is: not marked anew
    expect(options(wrapper)[1]?.find("[lang]").exists()).toBe(false);
    await options(wrapper)[0]?.trigger("click");
    expect(wrapper.emitted("choose")).toHaveLength(1);
  });

  it("keeps what was typed beside a refusal, which the field names, and takes nothing more while it is sent", async () => {
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve(HITS()));
    const wrapper = picker();
    await type(wrapper, "Spann");

    await wrapper.setProps({ busy: true });
    await input(wrapper).trigger("keydown", { key: "ArrowDown" });
    await input(wrapper).trigger("keydown", { key: "Enter" });
    await options(wrapper)[0]?.trigger("click");
    expect(wrapper.emitted("choose")).toBeUndefined();

    await wrapper.setProps({ busy: false, problem: { text: t("interpretation.concepts.linkFailed", { name: "Spannung" }), failed: true } });
    const alert = wrapper.get("[role=alert]");
    expect(alert.text()).toContain(t("interpretation.concepts.linkFailed", { name: "Spannung" }));
    expect(input(wrapper).attributes("aria-describedby")?.split(" ")).toContain(alert.attributes("id"));
    expect(input(wrapper).element.value).toBe("Spann");
  });
});

describe("a refusal in the picker", () => {
  const REFUSED = { text: "abgelehnt", failed: true };
  /** What was scrolled into sight: jsdom has no such thing. */
  function scrolls(): Element[] {
    const seen: Element[] = [];
    Element.prototype.scrollIntoView = function (this: Element) {
      seen.push(this);
    };
    return seen;
  }
  afterEach(() => {
    delete (Element.prototype as Partial<Element>).scrollIntoView;
  });

  it("stands at the field, above the list, and comes into sight, the keyboard where it was", async () => {
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve(HITS()));
    const wrapper = picker();
    await type(wrapper, "Spann");
    const button = proposing(wrapper, "Spann")?.element as HTMLElement;
    button.focus();
    const seen = scrolls();

    await wrapper.setProps({ problem: REFUSED });
    await flushPromises();

    const alert = wrapper.get("[role=alert]").element;
    expect(seen).toEqual([alert]);
    expect(document.activeElement).toBe(button);
    expect(alert.compareDocumentPosition(input(wrapper).element) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
    expect(alert.compareDocumentPosition(wrapper.get("[role=listbox]").element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("moves the page for nobody who went on elsewhere", async () => {
    const wrapper = picker();
    input(wrapper).element.blur();
    const seen = scrolls();

    await wrapper.setProps({ problem: REFUSED });
    await flushPromises();

    expect(seen).toEqual([]);
  });
});

describe("a concept in place of another", () => {
  it.each([
    ["content", "Inhalt suchen, der „Spannung“ ersetzt"],
    ["competency", "Kompetenz suchen, die „Spannung“ ersetzt"],
  ])("is looked for by a field that names the one it replaces: %s", (conceptClass, label) => {
    const wrapper = picker({ conceptClass, instead: "Spannung" });

    const shown = wrapper.get(`label[for="${input(wrapper).attributes("id")}"]`);
    expect(shown.text().replace(/[\u2068\u2069]/g, "")).toBe(label);
    expect(shown.classes()).not.toContain("visually-hidden");
  });
});

describe("a concept the search does not have", () => {
  it("proposes what was typed only by its own button", async () => {
    const answer = deferred<ConceptHit[]>();
    vi.spyOn(api, "findConcepts").mockReturnValueOnce(answer.promise).mockImplementation(() => Promise.resolve(HITS()));
    const wrapper = picker();
    await type(wrapper, " Spannungsteiler ");
    // not before the search has answered
    expect(proposing(wrapper, "Spannungsteiler")).toBeUndefined();
    answer.resolve([]);
    await flushPromises();

    await input(wrapper).trigger("keydown", { key: "Enter" });
    expect(wrapper.emitted("propose")).toBeUndefined();
    const button = proposing(wrapper, "Spannungsteiler");
    expect(button?.element.closest("[role=listbox]")).toBeNull();
    expect(button?.attributes("type")).toBe("button");
    await button?.trigger("click");
    expect(wrapper.emitted("propose")).toEqual([["Spannungsteiler"]]);
    expect(wrapper.emitted("choose")).toBeUndefined();

    // beside hits too: none of them may be the one meant
    await type(wrapper, "Spann");
    expect(options(wrapper)).toHaveLength(2);
    expect(proposing(wrapper, "Spann")).toBeDefined();
    vi.useRealTimers(); // axe waits by them
    const found = await violations(wrapper.html());
    expect(found, describeViolations(found)).toEqual([]);
  });

  it("proposes nothing while another is sent, nor what a failed search was for", async () => {
    vi.spyOn(api, "findConcepts").mockResolvedValueOnce([]).mockRejectedValueOnce(new ApiError("network", 0));
    const wrapper = picker();
    await type(wrapper, "Strom");
    await wrapper.setProps({ busy: true });

    expect(proposing(wrapper, "Strom")?.attributes("aria-disabled")).toBe("true");
    await proposing(wrapper, "Strom")?.trigger("click");
    expect(wrapper.emitted("propose")).toBeUndefined();

    await wrapper.setProps({ busy: false });
    await type(wrapper, "Stromkreis");
    expect(proposing(wrapper, "Stromkreis")).toBeUndefined();
  });

  it("offers no new competency, and says how one comes about", async () => {
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([]));
    const wrapper = picker({ conceptClass: "competency" });
    await type(wrapper, "Strom messen");

    expect(proposing(wrapper, "Strom messen")).toBeUndefined();
    expect(wrapper.get("[role=status]").text()).toBe(t("interpretation.picker.foundNone"));
    // said with the field, not left to be come upon
    const described = input(wrapper).attributes("aria-describedby")?.split(" ").map((id) => document.getElementById(id)?.textContent);
    expect(described).toContain(t("interpretation.picker.noCompetency"));
  });

  it.each(["content", "competency"])("is not to be proposed where one is only looked up, for no document: %s", async (conceptClass) => {
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve([]));
    const wrapper = picker({ conceptClass, documentId: undefined });
    await type(wrapper, "Strom");

    expect(proposing(wrapper, "Strom")).toBeUndefined();
    expect(wrapper.text()).not.toContain(t("interpretation.picker.noCompetency"));
    expect(wrapper.get("[role=status]").text()).toBe(t("interpretation.picker.foundNone"));
  });

  it("shows those the label may mean in place of what was found, until other words are typed", async () => {
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve(HITS()));
    const wrapper = picker();
    await type(wrapper, "Strom");
    (proposing(wrapper, "Strom")?.element as HTMLElement).focus();
    await proposing(wrapper, "Strom")?.trigger("click");

    await wrapper.setProps({ named: [hitOf("k7", "Strom", { qualifier: "Elektrik" })] });
    await flushPromises();

    expect(options(wrapper).map((one) => one.text())).toEqual(["Strom (Elektrik)"]);
    expect(wrapper.get("[role=status]").text()).toBe(t("interpretation.picker.named", { count: 1 }));
    // the way on is there: the list by the arrows, or a qualifier typed
    expect(document.activeElement).toBe(input(wrapper).element);
    expect(input(wrapper).element.value).toBe("Strom");
    await input(wrapper).trigger("keydown", { key: "ArrowDown" });
    await input(wrapper).trigger("keydown", { key: "Enter" });
    expect(wrapper.emitted("choose")).toEqual([[expect.objectContaining({ id: "k7" })]]);

    await type(wrapper, "Strom (Gewässer)");
    expect(options(wrapper)).toHaveLength(2);
    expect(proposing(wrapper, "Strom (Gewässer)")).toBeDefined();
  });

  it("shows none of them where nothing was proposed here", async () => {
    const wrapper = picker();

    await wrapper.setProps({ named: [hitOf("k7", "Strom")] });

    expect(options(wrapper)).toHaveLength(0);
    expect(wrapper.get("[role=status]").text()).toBe("");
  });

  it("keeps what was found where none the label may mean could be read", async () => {
    vi.spyOn(api, "findConcepts").mockImplementation(() => Promise.resolve(HITS()));
    const wrapper = picker();
    await type(wrapper, "Spann");
    await proposing(wrapper, "Spann")?.trigger("click");

    await wrapper.setProps({ named: [] });

    expect(options(wrapper)).toHaveLength(2);
  });
});
