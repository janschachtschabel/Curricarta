import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type DocumentFacets as Facets } from "@/api";
import DocumentFacets from "@/components/DocumentFacets.vue";
import { clearSession, setSession } from "@/session";

import { violations } from "./axe";
import { facetsOf } from "./coverageFixtures";

let shown: VueWrapper | null = null;

async function open(facets: Facets[], roles: ("nutzer" | "redaktion")[] = ["nutzer"]): Promise<VueWrapper> {
  setSession({ id: "0190-a", name: "Lehrkraft", roles });
  vi.spyOn(api, "getDocumentFacets").mockImplementation(() => Promise.resolve(structuredClone(facets)));
  shown = mount(DocumentFacets, { props: { documentId: "d1", refresh: 0 }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const facts = (wrapper: VueWrapper) =>
  Object.fromEntries(wrapper.findAll("dt").map((term) => [term.text(), (term.element.nextElementSibling as HTMLElement).textContent?.trim()]));
const button = (wrapper: VueWrapper, words: string) => wrapper.findAll("button").find((one) => one.text().startsWith(words));

beforeEach(() => {
  vi.restoreAllMocks();
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  clearSession();
  document.body.innerHTML = "";
});

describe("what a document's curricula are counted by", () => {
  it("tells every reader the subject, the grades, the school form and the stages, and offers no change", async () => {
    const wrapper = await open([facetsOf()]);

    expect(facts(wrapper)).toEqual({ Fach: "Physik", Klassen: "5 bis 9", Schulform: "Gymnasium", Bildungsstufen: "Sekundarstufe I" });
    expect(wrapper.find("button").exists()).toBe(false);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("says what is not known, and tells several curricula apart", async () => {
    const wrapper = await open([
      facetsOf({ subject: null, grades: null, school_forms: [], stages: [] }),
      facetsOf({ specification_id: "sp2", grades: { grade_from: 0, grade_to: 4 }, disagrees: ["subject"] }),
    ]);

    expect(wrapper.findAll("dd").slice(0, 4).map((one) => one.text())).toEqual(Array(4).fill("nicht bekannt"));
    expect(wrapper.findAll("h3").map((one) => one.text())).toEqual(["Lehrplan 1", "Lehrplan 2"]);
    expect(wrapper.text()).toContain("Vor Klasse 1 bis Klasse 4");
    expect(wrapper.text()).toContain("Die Angaben widersprechen sich: Fach.");
  });

  it("lets the editors correct it, sending only what they changed", async () => {
    const wrapper = await open([facetsOf()], ["redaktion"]);
    const set = vi.spyOn(api, "setDocumentFacets").mockResolvedValue(facetsOf({ subject: "chemie", subject_basis: "human", revision: 2 }));
    await button(wrapper, "Ändern")!.trigger("click");
    expect(document.activeElement).toBe(wrapper.get("select").element);
    expect(await violations(wrapper.html())).toEqual([]);

    await wrapper.get("select").setValue("chemie");
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(set).toHaveBeenCalledWith("d1", "sp1", { revision: 1, subject: "chemie" });
    expect(facts(wrapper).Fach).toBe("Chemie");
    expect(wrapper.find("form").exists()).toBe(false);
    expect(wrapper.get("[role=status]").text()).toBe("Fach und Klassen sind gespeichert.");
    expect(document.activeElement).toBe(button(wrapper, "Ändern")!.element);
  });

  it("sends once what is pressed twice while it is saved", async () => {
    const wrapper = await open([facetsOf()], ["redaktion"]);
    const set = vi.spyOn(api, "setDocumentFacets").mockReturnValue(new Promise(() => {}));
    await button(wrapper, "Ändern")!.trigger("click");
    await wrapper.get("select").setValue("chemie");

    await wrapper.get("form").trigger("submit");
    await wrapper.get("form").trigger("submit");

    expect(set).toHaveBeenCalledTimes(1);
    expect(button(wrapper, "Speichern")!.attributes("aria-disabled")).toBe("true");
  });

  it("asks for both grades in order, and says so at the form", async () => {
    const wrapper = await open([facetsOf()], ["redaktion"]);
    const set = vi.spyOn(api, "setDocumentFacets");
    await button(wrapper, "Ändern")!.trigger("click");
    await wrapper.findAll("select")[1].setValue("10");
    await wrapper.get("form").trigger("submit");

    expect(set).not.toHaveBeenCalled();
    expect(wrapper.get("[role=alert]").text()).toContain("„Bis Klasse“ darf nicht unter „Von Klasse“ liegen.");
  });

  it("keeps the entry where saving fails, and shows what another set meanwhile", async () => {
    const wrapper = await open([facetsOf()], ["redaktion"]);
    vi.spyOn(api, "setDocumentFacets").mockRejectedValue(new ApiError("server", 409, "stale_revision", "stale", { current: 2 }));
    await button(wrapper, "Ändern")!.trigger("click");
    await wrapper.get("select").setValue("chemie");
    vi.mocked(api.getDocumentFacets).mockResolvedValue([facetsOf({ revision: 2, subject: "biologie" })]);
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain("Fach und Klassen wurden nicht gespeichert.");
    expect((wrapper.get("select").element as HTMLSelectElement).value).toBe("chemie");
    expect(facts(wrapper).Fach).toBe("Biologie");
    // tried again, against what stands now
    await wrapper.get("form").trigger("submit");
    expect(api.setDocumentFacets).toHaveBeenLastCalledWith("d1", "sp1", { revision: 2, subject: "chemie" });
  });

  it("settles a lost answer by reading how it stands, and sends nothing twice", async () => {
    const wrapper = await open([facetsOf()], ["redaktion"]);
    const set = vi.spyOn(api, "setDocumentFacets").mockRejectedValue(new ApiError("network", 0));
    await button(wrapper, "Ändern")!.trigger("click");
    await wrapper.get("select").setValue("chemie");
    vi.mocked(api.getDocumentFacets).mockResolvedValue([facetsOf({ subject: "chemie", subject_basis: "human", revision: 2 })]);
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(set).toHaveBeenCalledTimes(1);
    expect(wrapper.get("[role=status]").text()).toBe("Fach und Klassen sind gespeichert.");
    expect(facts(wrapper).Fach).toBe("Chemie");
  });

  it("does not take another's change for its own where the answer is lost", async () => {
    const wrapper = await open([facetsOf()], ["redaktion"]);
    const set = vi.spyOn(api, "setDocumentFacets").mockRejectedValue(new ApiError("network", 0));
    await button(wrapper, "Ändern")!.trigger("click");
    await wrapper.get("select").setValue("chemie");
    vi.mocked(api.getDocumentFacets).mockResolvedValue([facetsOf({ subject: "biologie", subject_basis: "human", revision: 2 })]);
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(set).toHaveBeenCalledTimes(1);
    expect(wrapper.get("[role=alert]").text()).toContain("Jemand hat den Lehrplan inzwischen geändert.");
    expect((wrapper.get("select").element as HTMLSelectElement).value).toBe("chemie");
    expect(facts(wrapper).Fach).toBe("Biologie");
  });

  it("says a failed reading and reads again", async () => {
    const wrapper = await open([facetsOf()]);
    vi.mocked(api.getDocumentFacets).mockRejectedValueOnce(new Error("weg"));
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();
    expect(wrapper.get("[role=alert]").text()).toContain("Fach und Klassen wurden nicht geladen.");
    await wrapper.get("[role=alert] button").trigger("click");
    await flushPromises();
    expect(facts(wrapper).Fach).toBe("Physik");
  });
});
