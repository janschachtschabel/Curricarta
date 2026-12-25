import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { isolate } from "@/bidi";
import AuthorityPicker from "@/components/AuthorityPicker.vue";
import { t } from "@/i18n/de";

import { entryOf, introductionOf } from "./alignmentFixtures";
import { describeViolations, violations } from "./axe";

let shown: VueWrapper | null = null;

const ENTRIES = () => [
  entryOf("Q900000001", "Folge (Mathematik)", { description: "Erfundene Beschreibung" }),
  entryOf("Q900000002", "Folge", { ambiguous: true }),
  entryOf("Q900000003", "<b>Folge</b>"),
];

function picker(system: api.AlignmentSystem = "wikidata", conceptClass: api.AlignedClass = "content"): VueWrapper {
  shown = mount(AuthorityPicker, { props: { system, conceptClass }, attachTo: document.body });
  return shown;
}

const input = (wrapper: VueWrapper) => wrapper.get<HTMLInputElement>("[role=combobox]");
const options = (wrapper: VueWrapper) => wrapper.findAll("[role=option]");

async function type(wrapper: VueWrapper, words: string): Promise<void> {
  await input(wrapper).setValue(words);
  await vi.advanceTimersByTimeAsync(300);
  await flushPromises();
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
  document.body.innerHTML = "";
});

describe("an entry to choose", () => {
  it("is found and taken by keyboard alone, and how many were found is said", async () => {
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve(ENTRIES()));
    const wrapper = picker();
    expect(document.activeElement).toBe(input(wrapper).element);
    expect(wrapper.get("label").text()).toBe("Eintrag in Wikidata suchen");

    await type(wrapper, "Folge");
    expect(wrapper.get("[role=status]").text()).toBe("3 Einträge gefunden.");
    await input(wrapper).trigger("keydown", { key: "ArrowDown" });
    await input(wrapper).trigger("keydown", { key: "Enter" });

    expect(wrapper.emitted("choose")).toEqual([[expect.objectContaining({ id: "Q900000001" })]]);
    await input(wrapper).trigger("keydown", { key: "Escape" });
    await input(wrapper).trigger("keydown", { key: "Escape" });
    expect(wrapper.emitted("cancel")).toHaveLength(1);
  });

  it("is searched in its system for the class of what it is to be linked with, once the typing rests", async () => {
    const asked = vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([]));
    const wrapper = picker("esco", "competency");

    await input(wrapper).setValue("mes");
    await vi.advanceTimersByTimeAsync(299);
    await input(wrapper).setValue("messen");
    await vi.advanceTimersByTimeAsync(299);
    expect(asked).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    await flushPromises();

    expect(asked.mock.calls).toEqual([["esco", "messen", "competency"]]);
    expect(wrapper.get("[role=status]").text()).toContain("Kein Eintrag gefunden.");
  });

  it("says what is searched: beginnings and ids where the names are searched, words in ESCO", async () => {
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([]));
    const described = (wrapper: VueWrapper) =>
      (input(wrapper).attributes("aria-describedby") ?? "").split(" ").map((id) => document.getElementById(id)?.textContent?.trim());

    for (const system of ["wikidata", "gnd"] as const) {
      const wrapper = picker(system);
      expect(described(wrapper)).toContain(t("alignments.picker.byBeginning"));
      await type(wrapper, "lampe");
      expect(wrapper.get("[role=status]").text()).toBe(t("alignments.picker.foundNoneByBeginning"));
      wrapper.unmount();
    }
    const wrapper = picker("esco", "competency");
    expect(wrapper.text()).not.toContain(t("alignments.picker.byBeginning"));
    await type(wrapper, "lampe");
    expect(wrapper.get("[role=status]").text()).toBe(t("alignments.picker.foundNone"));
  });

  it("is told by its description and id, a page that only lists meanings as one, and its words are text", async () => {
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve(ENTRIES()));
    const wrapper = picker();
    await type(wrapper, "Folge");

    const [first, second, third] = options(wrapper);
    expect(first.text()).toContain("Erfundene Beschreibung");
    expect(first.text()).toContain("Q900000001");
    expect(first.text()).not.toContain("Begriffsklärung");
    expect(second.text()).toContain("Begriffsklärung");
    expect(third.text()).toContain("<b>Folge</b>");
    expect(third.find("b").exists()).toBe(false);
    vi.useRealTimers(); // axe waits by them
    const found = await violations(wrapper.html());
    expect(found, describeViolations(found)).toEqual([]);
  });
});

describe("the introductions of the entries found", () => {
  const LONG = `Anfang des Textes ${"und ein Wort ".repeat(30)}am Ende.`;
  const SAID = () => [
    entryOf("Q900000001", "Folge (Mathematik)", { introduction: introductionOf("Folge (Erfindung)", { text: LONG }) }),
    entryOf("Q900000002", "Folge", { description: "Ohne Artikel" }),
    entryOf("Q900000003", "Folgen", { introduction: introductionOf("Folgen", { text: "<b>Kurz</b>." }) }),
  ];
  const plain = (words: string) => words.replace(/[\u2068\u2069]/g, "").replace(/\s+/g, " ");
  const toggle = (wrapper: VueWrapper) => wrapper.get("button[aria-expanded]");

  async function found(entries = SAID()): Promise<VueWrapper> {
    vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve(entries));
    const wrapper = picker();
    await type(wrapper, "Folge");
    return wrapper;
  }

  it("tell the entries apart by a few words, each with its article and licence, and no link inside the list", async () => {
    const [first, second, third] = options(await found());

    expect(plain(first.text())).toContain("Anfang des Textes und ein Wort");
    expect(first.text()).not.toContain("am Ende.");
    expect(plain(first.text())).toContain(" … (Wikipedia, „Folge (Erfindung)“, CC BY-SA 4.0)");
    expect(second.text()).not.toContain("Wikipedia");
    expect(third.text()).toContain("<b>Kurz</b>.");
    expect(document.querySelector("[role=listbox] a, [role=listbox] button, [role=listbox] b")).toBeNull();
  });

  it("describe an entry, whose name is what tells it by, its id too", async () => {
    const [first, second] = options(await found());
    const said = (option: ReturnType<typeof options>[number], by: string) => document.getElementById(option.attributes(by) ?? "")?.textContent ?? "";

    expect(said(first, "aria-labelledby")).toContain("Folge (Mathematik)");
    expect(said(first, "aria-labelledby")).toContain("Q900000001");
    expect(said(first, "aria-labelledby")).not.toContain("Wikipedia");
    expect(plain(said(first, "aria-describedby"))).toMatch(/^Anfang des Textes .*„Folge \(Erfindung\)“, CC BY-SA 4\.0\)$/);
    expect(first.text().indexOf("Q900000001")).toBeLessThan(first.text().indexOf("Anfang"));
    // one without is named by all it holds
    expect(second.attributes("aria-labelledby")).toBeUndefined();
    expect(second.attributes("aria-describedby")).toBeUndefined();
  });

  it("keep words written from right to left to themselves", async () => {
    const wrapper = await found([entryOf("Q900000001", "كلمة", { introduction: introductionOf("كلمة", { text: "كلمة مخترعة." }) })]);
    expect(options(wrapper)[0].text()).toContain(`${isolate("كلمة مخترعة.")} (Wikipedia, „${isolate("كلمة")}“`);

    await toggle(wrapper).trigger("click");

    expect(wrapper.get("[data-test=picker-introductions] li p bdi").text()).toBe("كلمة");
  });

  it("stand below the hint on the search, and fold in as another word is searched", async () => {
    const wrapper = await found();
    const hint = wrapper.get(".authority-picker__note").element;
    const below = wrapper.get("[data-test=picker-introductions]").element;
    expect(hint.compareDocumentPosition(below) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await toggle(wrapper).trigger("click");
    expect(wrapper.findAll("figure")).toHaveLength(2);

    await type(wrapper, "Folgen");

    expect(toggle(wrapper).attributes("aria-expanded")).toBe("false");
    expect(wrapper.findAll("figure")).toEqual([]);
  });

  it("are sourced in one line below the list, and folded out whole, each cited with its links", async () => {
    const wrapper = await found();
    const source = wrapper.get("[data-test=picker-introductions]");
    expect(plain(source.text())).toContain("Auszüge aus Artikeln der Wikipedia, Stand 14.12.2026. Lizenz: CC BY-SA 4.0");
    expect(source.findAll("a").map((link) => link.attributes("href"))).toEqual(["https://creativecommons.org/licenses/by-sa/4.0/deed.de"]);
    expect(wrapper.findAll("figure")).toEqual([]);
    expect(toggle(wrapper).text()).toBe("2 Auszüge ganz zeigen, mit Links zu den Artikeln");
    // a native button: Tab leads to it from the field, Enter and the space bar press it
    expect(toggle(wrapper).element.tagName).toBe("BUTTON");

    await toggle(wrapper).trigger("click");

    expect(toggle(wrapper).attributes("aria-expanded")).toBe("true");
    const whole = document.getElementById(toggle(wrapper).attributes("aria-controls") ?? "");
    expect(whole?.querySelectorAll("li")).toHaveLength(2);
    expect(whole?.querySelector("li")?.textContent).toContain("Folge (Mathematik)");
    expect(whole?.querySelector("li")?.textContent).toContain("Q900000001");
    expect(whole?.querySelector("blockquote")?.textContent).toBe(LONG);
    expect(whole?.querySelector("a")?.getAttribute("href")).toBe("https://de.wikipedia.org/wiki/Folge_(Erfindung)");
    expect(wrapper.emitted("choose")).toBeUndefined();
    vi.useRealTimers(); // axe waits by them
    const problems = await violations(wrapper.html());
    expect(problems, describeViolations(problems)).toEqual([]);

    await toggle(wrapper).trigger("click");
    expect(wrapper.findAll("figure")).toEqual([]);
  });

  it("leave no line where no entry has one", async () => {
    const wrapper = await found(ENTRIES());

    expect(wrapper.find("[data-test=picker-introductions]").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("Wikipedia");
  });
});
