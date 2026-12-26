import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type DocumentWork } from "@/api";
import WorkForm from "@/components/WorkForm.vue";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";

import { violations as axeViolations } from "./axe";
import { documentOf } from "./documentFixtures";

let shown: VueWrapper | null = null;

/** axe waits by the clock: the real one, from here on. */
function violations(html: string): Promise<unknown[]> {
  vi.useRealTimers();
  return axeViolations(html);
}

const KLP: DocumentWork = { id: "w1", title: "Kernlehrplan Physik", region: "DE-NW", short_title: "klp-physik", iri: null };

/** Types the words and lets the search rest. */
async function search(wrapper: VueWrapper, words: string): Promise<void> {
  await wrapper.get("[role=combobox]").setValue(words);
  await vi.advanceTimersByTimeAsync(300);
  await flushPromises();
}

/** Looks the work up and takes it by the keyboard alone. */
async function choose(wrapper: VueWrapper): Promise<void> {
  await search(wrapper, "Physik");
  await wrapper.get("[role=combobox]").trigger("keydown", { key: "ArrowDown" });
  await wrapper.get("[role=combobox]").trigger("keydown", { key: "Enter" });
}

async function form(): Promise<VueWrapper> {
  shown = mount(WorkForm, { props: { document: documentOf() }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const control = <T extends HTMLElement = HTMLInputElement>(wrapper: VueWrapper, label: string) => {
  // a required field's label says so after its name (forms.required)
  const found = wrapper.findAll("label").find((one) => [label, t("forms.required", { label })].includes(one.text()));
  if (!found) throw new Error(label);
  return found.attributes("for") ? wrapper.get<T>(`#${found.attributes("for")}`) : found.get<T>("input");
};
const save = (wrapper: VueWrapper) => wrapper.get("form").trigger("submit");

// a field's error, inside its field and named by it, the keyboard on the field
function errorAt(wrapper: VueWrapper, input: { attributes: (name: string) => string | undefined; element: Element }) {
  const error = wrapper.get(`#${input.attributes("id")}-error`);
  expect(input.attributes("aria-invalid")).toBe("true");
  expect(input.attributes("aria-describedby")).toContain(error.attributes("id"));
  expect(globalThis.document.activeElement).toBe(input.element);
  expect(wrapper.find("[role=alert]").exists()).toBe(false);
  return error.text();
}

async function fillNew(wrapper: VueWrapper, shortTitle = "klp-physik"): Promise<void> {
  await control(wrapper, t("documents.page.edition.workNew")).setValue(true);
  await control(wrapper, t("documents.page.edition.workTitle")).setValue("Kernlehrplan Physik");
  await control<HTMLSelectElement>(wrapper, t("documents.page.edition.workRegion")).setValue("DE-NW");
  await control(wrapper, t("documents.page.edition.workShortTitle")).setValue(shortTitle);
}

/** The most signs GET /works takes (backend app/api/works.py). */
const MOST = 200;

beforeEach(() => {
  vi.restoreAllMocks();
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  vi.spyOn(api, "findWorks").mockImplementation(() => Promise.resolve({ works: [KLP], truncated: false }));
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
  document.body.innerHTML = "";
});

describe("the form of a document's work", () => {
  it("asks with no more signs than the search takes", async () => {
    const wrapper = await form();
    expect(wrapper.get("[role=combobox]").attributes("maxlength")).toBe(String(MOST));

    await search(wrapper, "x".repeat(MOST + 50));

    expect(vi.mocked(api.findWorks).mock.lastCall?.[0]).toHaveLength(MOST);
  });

  it("finds a work by its title among many", async () => {
    const wrapper = await form();
    expect(api.findWorks).not.toHaveBeenCalled(); // nothing before a word is typed
    expect(globalThis.document.activeElement).toBe(globalThis.document.body); // the page opens with it: it takes no keyboard

    vi.mocked(api.findWorks).mockResolvedValueOnce({
      works: [KLP, { ...KLP, id: "w2", title: "Kernlehrplan Physik Oberstufe" }],
      truncated: true,
    });
    await search(wrapper, " Physik ");

    expect(api.findWorks).toHaveBeenCalledExactlyOnceWith("Physik", 20);
    expect(wrapper.findAll("[role=option]").map((one) => one.text())).toEqual([
      "Kernlehrplan Physik (Nordrhein-Westfalen, klp-physik)",
      "Kernlehrplan Physik Oberstufe (Nordrhein-Westfalen, klp-physik)",
    ]);
    expect(wrapper.text()).toContain(t("documents.page.edition.workFoundMost", { count: 2 }));
    expect(control(wrapper, t("documents.page.edition.workChosen")).attributes("aria-required")).toBe("true");
    const listed = wrapper.html();

    await wrapper.findAll("[role=option]")[1].trigger("click");
    expect(wrapper.text()).toContain("Gewählt: Kernlehrplan Physik Oberstufe (Nordrhein-Westfalen, klp-physik)");
    expect(wrapper.get("[role=combobox]").attributes("aria-expanded")).toBe("false");
    expect(await violations(listed)).toEqual([]);
  });

  it("lets a choice go once other words are typed", async () => {
    const sent = vi.spyOn(api, "setWork");
    const wrapper = await form();
    await choose(wrapper);

    await wrapper.get("[role=combobox]").setValue("Chemie");
    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(wrapper.text()).not.toContain("Gewählt:");
  });

  // Enter did nothing and said nothing, and the field kept the words typed (browser trial, M10)
  it("answers each Enter in the search, and holds the name of the work chosen", async () => {
    const wrapper = await form();
    const field = wrapper.get<HTMLInputElement>("[role=combobox]");
    const said = () => wrapper.get(".search-picker__status").text();

    await field.trigger("keydown", { key: "Enter" });
    expect(said()).toBe("Tippe zuerst, was du suchst.");
    expect(api.findWorks).not.toHaveBeenCalled();

    await field.setValue("Physik");
    expect(said()).toBe("");
    await field.trigger("keydown", { key: "Enter" }); // at once, without waiting for the typing to rest
    await flushPromises();
    expect(api.findWorks).toHaveBeenCalledExactlyOnceWith("Physik", 20);
    await field.trigger("keydown", { key: "Enter" });
    expect(said()).toBe("Geh mit den Pfeiltasten zu einem Treffer; die Eingabetaste übernimmt ihn.");

    await field.trigger("keydown", { key: "ArrowDown" });
    await field.trigger("keydown", { key: "Enter" });
    await flushPromises();
    expect(field.element.value).toBe("Kernlehrplan Physik");
    const chosen = "Gewählt: Kernlehrplan Physik (Nordrhein-Westfalen, klp-physik)";
    expect(said()).toBe(chosen);
    await vi.advanceTimersByTimeAsync(300);
    expect(api.findWorks).toHaveBeenCalledTimes(1); // the name set is no search
    const held = wrapper.get(".search-picker__status").element.textContent;
    await field.trigger("keydown", { key: "Enter" });
    expect(said()).toBe(chosen);
    expect(wrapper.get(".search-picker__status").element.textContent).not.toBe(held); // said again
  });

  it("sets a work there is", async () => {
    const sent = vi.spyOn(api, "setWork").mockResolvedValue(documentOf({ work: KLP }));
    const wrapper = await form();

    await choose(wrapper);
    await save(wrapper);
    await flushPromises();

    expect(sent).toHaveBeenCalledWith("d1", { work_id: "w1" });
    expect(wrapper.emitted("saved")).toHaveLength(1); // said where the form goes with it (DocumentEdition)
  });

  it("asks for a work to choose before it sends", async () => {
    const sent = vi.spyOn(api, "setWork");
    const wrapper = await form();

    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(errorAt(wrapper, control(wrapper, t("documents.page.edition.workChosen")))).toContain(
      t("documents.page.edition.workChoose"),
    );
  });

  it("makes a new work of its title, its land and its short title", async () => {
    const sent = vi.spyOn(api, "setWork").mockResolvedValue(documentOf({ work: KLP }));
    const wrapper = await form();

    await fillNew(wrapper);
    await save(wrapper);
    await flushPromises();

    expect(sent).toHaveBeenCalledWith("d1", { title: "Kernlehrplan Physik", region: "DE-NW", short_title: "klp-physik" });
    expect(wrapper.emitted("saved")).toHaveLength(1);
  });

  it("says a short title the IRI cannot take at its field, sending nothing", async () => {
    const sent = vi.spyOn(api, "setWork");
    const wrapper = await form();

    await fillNew(wrapper, "KLP Physik");
    await save(wrapper);

    const short = control(wrapper, t("documents.page.edition.workShortTitle"));
    expect(sent).not.toHaveBeenCalled();
    expect(errorAt(wrapper, short)).toContain(t("documents.page.edition.workShortTitleBad"));
    expect(short.attributes("aria-describedby")).toContain(`${short.attributes("id")}-hint`);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("says a short title's problem where the keyboard rests on that field, Enter pressed there", async () => {
    const sent = vi.spyOn(api, "setWork");
    const wrapper = await form();

    await fillNew(wrapper, "KLP Physik");
    const short = control(wrapper, t("documents.page.edition.workShortTitle"));
    (short.element as HTMLElement).focus();
    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(globalThis.document.activeElement).toBe(short.element);
    expect(short.attributes("aria-invalid")).toBe("true");
    expect(wrapper.get("[role=status]").text()).toBe(
      t("documents.page.edition.fieldProblem", {
        field: t("documents.page.edition.workShortTitle"),
        problem: t("documents.page.edition.workShortTitleBad"),
      }),
    );
  });

  it("offers the work there is already of that name, and sets it only once it is chosen and sent", async () => {
    const sent = vi.spyOn(api, "setWork").mockRejectedValue(new ApiError("server", 409, "work_exists", "Exists.", { work: KLP }));
    const wrapper = await form();
    await fillNew(wrapper);
    await save(wrapper);
    await flushPromises();
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("work_exists"));
    const offer = wrapper.get("[data-test=work-exists]");
    expect(offer.text()).toContain("Kernlehrplan Physik (Nordrhein-Westfalen, klp-physik)");
    const html = wrapper.html();

    await offer.get("button").trigger("click");
    await flushPromises();
    expect(sent).toHaveBeenCalledTimes(1);
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(globalThis.document.activeElement).toBe(wrapper.get("[role=combobox]").element);
    expect(wrapper.text()).toContain("Gewählt: Kernlehrplan Physik (Nordrhein-Westfalen, klp-physik)");

    sent.mockResolvedValue(documentOf({ work: KLP }));
    await save(wrapper);
    expect(sent).toHaveBeenLastCalledWith("d1", { work_id: "w1" });
    expect(await violations(html)).toEqual([]);
  });

  it("offers it no more once the next answer is another", async () => {
    const sent = vi.spyOn(api, "setWork").mockRejectedValueOnce(new ApiError("server", 409, "work_exists", "Exists.", { work: KLP }));
    const wrapper = await form();
    await fillNew(wrapper);
    await save(wrapper);
    await flushPromises();
    sent.mockRejectedValue(new ApiError("server", 409, "job_open", "Open."));
    await save(wrapper);
    await flushPromises();
    expect(wrapper.find("[data-test=work-exists]").exists()).toBe(false);
  });

  it("offers none where the server names none", async () => {
    vi.spyOn(api, "setWork").mockRejectedValue(new ApiError("server", 409, "work_exists", "Exists."));
    const wrapper = await form();
    await fillNew(wrapper);
    await save(wrapper);
    await flushPromises();
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("work_exists"));
    expect(wrapper.find("[data-test=work-exists]").exists()).toBe(false);
  });

  it("sets nothing more once the work is set: the form goes with it", async () => {
    const sent = vi.spyOn(api, "setWork").mockResolvedValue(documentOf({ work: KLP }));
    const wrapper = await form();

    await choose(wrapper);
    await save(wrapper);
    await flushPromises();
    await save(wrapper);
    await flushPromises();

    expect(sent).toHaveBeenCalledTimes(1);
    expect(wrapper.get("button[type=submit]").attributes("aria-disabled")).toBe("true");
  });

  // "Werk setzen" with three empty fields named one of them (UI review m6)
  it("says every missing field of a new work at one press, the keyboard at the first", async () => {
    const wrapper = await form();
    await control(wrapper, t("documents.page.edition.workNew")).setValue(true);
    (wrapper.get("button[type=submit]").element as HTMLElement).focus();

    await save(wrapper);

    expect(errorAt(wrapper, control(wrapper, t("documents.page.edition.workTitle")))).toContain(
      t("documents.tree.problems.required"),
    );
    for (const label of ["workRegion", "workShortTitle"] as const) {
      const input = control(wrapper, t(`documents.page.edition.${label}`));
      expect(input.attributes("aria-invalid"), label).toBe("true");
      expect(input.attributes("aria-required"), label).toBe("true");
    }
  });

  it("asks for the new work's title before it sends", async () => {
    const sent = vi.spyOn(api, "setWork");
    const wrapper = await form();

    await fillNew(wrapper);
    await control(wrapper, t("documents.page.edition.workTitle")).setValue("  ");
    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(errorAt(wrapper, control(wrapper, t("documents.page.edition.workTitle")))).toContain(
      t("documents.tree.problems.required"),
    );
  });

  it("asks for the new work's land before it sends", async () => {
    const sent = vi.spyOn(api, "setWork");
    const wrapper = await form();

    await fillNew(wrapper);
    await control<HTMLSelectElement>(wrapper, t("documents.page.edition.workRegion")).setValue("");
    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(errorAt(wrapper, control(wrapper, t("documents.page.edition.workRegion")))).toContain(
      t("documents.page.edition.workRegionChoose"),
    );
  });

  it("says the server's problem with a field at the field", async () => {
    vi.spyOn(api, "setWork").mockRejectedValue(
      new ApiError("server", 422, "invalid_field", "Bad.", { field: "region", problem: "not_offered" }),
    );
    const wrapper = await form();

    await fillNew(wrapper);
    await save(wrapper);
    await flushPromises();

    expect(errorAt(wrapper, control(wrapper, t("documents.page.edition.workRegion")))).toContain(
      t("documents.tree.problems.not_offered"),
    );
  });

  it("says a problem of a field the form does not hold above the button", async () => {
    vi.spyOn(api, "setWork").mockRejectedValue(
      new ApiError("server", 422, "invalid_field", "Bad.", { field: "colour", problem: "not_offered" }),
    );
    const wrapper = await form();

    await fillNew(wrapper);
    await save(wrapper);
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.tree.problems.not_offered"));
    expect(wrapper.find("[aria-invalid]").exists()).toBe(false);
  });

  it("says a refusal and another failure above the button, reading nothing again", async () => {
    vi.spyOn(api, "setWork")
      .mockRejectedValueOnce(new ApiError("forbidden", 403, "not_editor"))
      .mockRejectedValueOnce(new ApiError("network", 0));
    const wrapper = await form();

    await choose(wrapper);
    await save(wrapper);
    await flushPromises();
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("not_editor"));
    await save(wrapper);
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.edition.workFailed"));
    expect(wrapper.emitted("changed")).toBeUndefined();
  });

  it("says a document named meanwhile and has it read again", async () => {
    vi.spyOn(api, "setWork").mockRejectedValue(new ApiError("server", 409, "named"));
    const wrapper = await form();

    await choose(wrapper);
    await save(wrapper);
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("named"));
    expect(wrapper.emitted("changed")).toHaveLength(1);
  });

  it("says that no work was found, and that the search did not go through, a new one to be made in either case", async () => {
    vi.mocked(api.findWorks).mockResolvedValueOnce({ works: [], truncated: false });
    const wrapper = await form();
    await search(wrapper, "Chemie");
    expect(wrapper.text()).toContain(t("documents.page.edition.workFoundNone"));

    vi.mocked(api.findWorks).mockRejectedValueOnce(new ApiError("network", 0));
    await search(wrapper, "Physik");
    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.picker.failed"));
    expect(control(wrapper, t("documents.page.edition.workNew")).attributes("type")).toBe("radio");
    expect(await violations(wrapper.html())).toEqual([]);
  });
});
