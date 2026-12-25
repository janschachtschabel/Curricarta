import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import AuthorityPicker from "@/components/AuthorityPicker.vue";
import { t } from "@/i18n/de";

import { entryOf } from "./alignmentFixtures";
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
