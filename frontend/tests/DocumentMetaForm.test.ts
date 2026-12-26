import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type CurriculumDocument } from "@/api";
import DocumentMetaForm from "@/components/DocumentMetaForm.vue";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";

import { violations } from "./axe";
import { documentOf } from "./documentFixtures";

let shown: VueWrapper | null = null;

const DOCUMENT = documentOf({ title: "Kernlehrplan Physik", issuer: "MSB NRW", edition: null });

function form(document: CurriculumDocument = DOCUMENT): VueWrapper {
  shown = mount(DocumentMetaForm, { props: { document }, attachTo: document_body() });
  return shown;
}

// the page's body, named apart from the prop `document`
function document_body(): HTMLElement {
  return globalThis.document.body;
}

const field = (wrapper: VueWrapper, label: string) => {
  const found = wrapper.findAll("label").find((one) => one.text() === label);
  if (!found) throw new Error(label);
  return wrapper.get<HTMLInputElement>(`#${found.attributes("for")}`);
};
const issuer = (wrapper: VueWrapper) => field(wrapper, t("documents.page.edition.issuer"));
const edition = (wrapper: VueWrapper) => field(wrapper, t("documents.page.edition.edition"));
const title = (wrapper: VueWrapper) => field(wrapper, t("documents.page.edition.title"));
const save = (wrapper: VueWrapper) => wrapper.get("form").trigger("submit");
const status = (wrapper: VueWrapper) => wrapper.get("[role=status]").text();

// a field's error, inside its field and named by it, the keyboard on the field
function errorAt(wrapper: VueWrapper, input: { attributes: (name: string) => string | undefined; element: Element }) {
  const error = wrapper.get(`#${input.attributes("id")}-error`);
  expect(input.attributes("aria-invalid")).toBe("true");
  expect(input.attributes("aria-describedby")).toContain(error.attributes("id"));
  expect(globalThis.document.activeElement).toBe(input.element);
  expect(wrapper.find("[role=alert]").exists()).toBe(false);
  return error.text();
}

beforeEach(() => {
  vi.restoreAllMocks();
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  globalThis.document.body.innerHTML = "";
});

describe("the form of a document's title, issuer and edition", () => {
  it("holds the document's values, each field named and described", async () => {
    const wrapper = form();

    expect([title(wrapper).element.value, issuer(wrapper).element.value, edition(wrapper).element.value]).toEqual([
      "Kernlehrplan Physik",
      "MSB NRW",
      "",
    ]);
    expect(issuer(wrapper).attributes("aria-describedby")).toBeTruthy();
    expect(wrapper.get("button[type=submit]").text()).toBe(t("documents.page.edition.save"));
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("sends only what changed, says it is saved and has the document read again", async () => {
    const sent = vi.spyOn(api, "editDocument").mockResolvedValue({ ...DOCUMENT, edition: "2019" });
    const wrapper = form();

    await edition(wrapper).setValue(" 2019 ");
    await save(wrapper);
    await flushPromises();

    expect(sent).toHaveBeenCalledWith("d1", { edition: "2019" }, { edition: null });
    expect(status(wrapper)).toBe(t("documents.page.edition.saved"));
    expect(wrapper.emitted("changed")).toHaveLength(1);
  });

  it("asks nothing where nothing changed, and says so", async () => {
    const sent = vi.spyOn(api, "editDocument");
    const wrapper = form();

    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(status(wrapper)).toBe(t("documents.page.edition.unchanged"));
  });

  it("says a field's problem at the field, the keyboard taken there", async () => {
    vi.spyOn(api, "editDocument").mockRejectedValue(
      new ApiError("server", 422, "invalid_field", "Bad.", { field: "issuer", problem: "too_long" }),
    );
    const wrapper = form();

    await issuer(wrapper).setValue("Ministerium");
    (wrapper.get("button[type=submit]").element as HTMLElement).focus(); // pressed
    await save(wrapper);
    await flushPromises();

    expect(errorAt(wrapper, issuer(wrapper))).toContain(t("documents.tree.problems.too_long"));
    expect(title(wrapper).attributes("aria-invalid")).toBeUndefined();
    expect(issuer(wrapper).element.value).toBe("Ministerium"); // the entry kept
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("keeps what the user typed on while a save ran", async () => {
    let answer: (saved: CurriculumDocument) => void = () => undefined;
    const sent = vi
      .spyOn(api, "editDocument")
      .mockReturnValueOnce(new Promise((resolve) => (answer = resolve)))
      .mockResolvedValue({ ...DOCUMENT, title: "Neuer Titel" });
    const wrapper = form();

    await title(wrapper).setValue("Neu");
    await save(wrapper);
    await title(wrapper).setValue("Neuer Titel");
    answer({ ...DOCUMENT, title: "Neu" });
    await flushPromises();
    expect(title(wrapper).element.value).toBe("Neuer Titel");
    await save(wrapper);
    await flushPromises();

    expect(sent).toHaveBeenLastCalledWith("d1", { title: "Neuer Titel" }, { title: "Neu" });
  });

  it("says a field's problem where the keyboard went elsewhere meanwhile, leaving it there", async () => {
    let refuse: (error: ApiError) => void = () => undefined;
    vi.spyOn(api, "editDocument").mockReturnValue(new Promise((_resolve, reject) => (refuse = reject)));
    const wrapper = form();

    await issuer(wrapper).setValue("Ministerium");
    (wrapper.get("button[type=submit]").element as HTMLElement).focus();
    await save(wrapper);
    (title(wrapper).element as HTMLElement).focus();
    refuse(new ApiError("server", 422, "invalid_field", "Bad.", { field: "issuer", problem: "too_long" }));
    await flushPromises();

    expect(globalThis.document.activeElement).toBe(title(wrapper).element);
    expect(issuer(wrapper).attributes("aria-invalid")).toBe("true");
    expect(status(wrapper)).toBe(
      t("documents.page.edition.fieldProblem", {
        field: t("documents.page.edition.issuer"),
        problem: t("documents.tree.problems.too_long"),
      }),
    );
  });

  it("says a problem of a field the form does not hold above the button", async () => {
    vi.spyOn(api, "editDocument").mockRejectedValue(
      new ApiError("server", 422, "invalid_field", "Bad.", { field: "sector", problem: "not_offered" }),
    );
    const wrapper = form();

    await issuer(wrapper).setValue("Ministerium");
    await save(wrapper);
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.tree.problems.not_offered"));
    expect(wrapper.find("[aria-invalid]").exists()).toBe(false);
  });

  it("says a document closed to the change meanwhile and has it read again", async () => {
    vi.spyOn(api, "editDocument").mockRejectedValue(new ApiError("server", 409, "frozen"));
    const wrapper = form();

    await issuer(wrapper).setValue("Ministerium");
    await save(wrapper);
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("frozen"));
    expect(wrapper.emitted("changed")).toHaveLength(1);
  });

  it("says another refusal by its code, reading nothing again", async () => {
    vi.spyOn(api, "editDocument").mockRejectedValue(new ApiError("server", 409, "job_open"));
    const wrapper = form();

    await issuer(wrapper).setValue("Ministerium");
    await save(wrapper);
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("job_open"));
    expect(wrapper.emitted("changed")).toBeUndefined();
  });

  it("says another failure as one, the entry kept", async () => {
    vi.spyOn(api, "editDocument").mockRejectedValue(new ApiError("network", 0));
    const wrapper = form();

    await issuer(wrapper).setValue("Ministerium");
    await save(wrapper);
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.edition.saveFailed"));
    expect(issuer(wrapper).element.value).toBe("Ministerium");
  });

  it("sends nothing more while it saves", async () => {
    const sent = vi.spyOn(api, "editDocument").mockReturnValue(new Promise(() => {}));
    const wrapper = form();

    await issuer(wrapper).setValue("Ministerium");
    await save(wrapper);
    await save(wrapper);

    expect(sent).toHaveBeenCalledTimes(1);
    expect(wrapper.get("button[type=submit]").attributes("aria-disabled")).toBe("true");
  });

  it("holds the issuer and the edition as they are once the document has its IRI", () => {
    const named = documentOf({ ...DOCUMENT, iri: "https://example.org/kk/doc/de-nw/msb-nrw/klp/2019", edition: "2019" });
    const wrapper = form(named);

    expect([issuer(wrapper).attributes("readonly"), edition(wrapper).attributes("readonly")]).toEqual(["", ""]);
    expect(title(wrapper).attributes("readonly")).toBeUndefined();
    expect(wrapper.text()).toContain(t("documents.page.edition.named"));
  });

  it("takes values read meanwhile into the fields left as they were, and holds nothing stale after a save", async () => {
    const bare = documentOf({ title: "Alt", issuer: null, edition: null });
    const sent = vi.spyOn(api, "editDocument").mockResolvedValue({ ...bare, title: "Neu", issuer: "MSB", edition: "2019" });
    const wrapper = form(bare);

    await title(wrapper).setValue("Neu");
    await wrapper.setProps({ document: { ...bare, issuer: "MSB", edition: "2019" } }); // the extraction filled them
    expect([title(wrapper).element.value, issuer(wrapper).element.value, edition(wrapper).element.value]).toEqual([
      "Neu",
      "MSB",
      "2019",
    ]);
    await save(wrapper);
    await flushPromises();
    await save(wrapper);

    expect(sent).toHaveBeenCalledTimes(1);
    expect(sent).toHaveBeenCalledWith("d1", { title: "Neu" }, { title: bare.title });
    expect(wrapper.get("[role=status]").text()).toBe(t("documents.page.edition.unchanged"));
  });

  it("keeps an entry not yet saved where the document is read again, and takes the saved values after a save", async () => {
    vi.spyOn(api, "editDocument").mockResolvedValue({ ...DOCUMENT, issuer: "Ministerium" });
    const wrapper = form();

    await edition(wrapper).setValue("2019");
    await wrapper.setProps({ document: { ...DOCUMENT } }); // read again, unchanged
    expect(edition(wrapper).element.value).toBe("2019");

    await edition(wrapper).setValue("");
    await issuer(wrapper).setValue("Ministerium");
    await save(wrapper);
    await flushPromises();
    await wrapper.setProps({ document: { ...DOCUMENT, issuer: "Ministerium", edition: "2020" } });

    expect([issuer(wrapper).element.value, edition(wrapper).element.value]).toEqual(["Ministerium", "2020"]);
  });
});

describe("the countries of a document", () => {
  it("are put right by hand, also under an IRI, and sent as they are ticked", async () => {
    const saved = documentOf({ iri: "https://example.org/doc/a", regions: ["DE-BY"] });
    const sent = vi.spyOn(api, "editDocument").mockResolvedValue(saved);
    const wrapper = mount(DocumentMetaForm, { props: { document: { ...saved, regions: ["DE-NW"] } }, attachTo: document.body });
    const box = (code: string) => wrapper.get<HTMLInputElement>(`input[value="${code}"]`);
    expect([box("DE-NW").element.checked, box("DE-BY").element.checked]).toEqual([true, false]);

    await box("DE-BY").setValue(true);
    await box("DE-NW").setValue(false);
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(sent).toHaveBeenCalledWith("d1", { regions: ["DE-BY"] }, { regions: ["DE-NW"] });
    expect(box("DE-BY").element.checked).toBe(true);
    // read again with another's change: what was not touched takes it
    await wrapper.setProps({ document: { ...saved, regions: ["DE-HE"] } });
    expect(box("DE-HE").element.checked).toBe(true);
    expect(wrapper.text()).toContain("Ohne Auswahl zählt das Land des Werks.");
    expect(wrapper.text()).toContain("Die IRI bleibt gleich.");
    // without an IRI there is none to stay as it is
    await wrapper.setProps({ document: { ...saved, iri: null } });
    expect(wrapper.text()).not.toContain("IRI bleibt gleich");
    wrapper.unmount();
  });

  it("set by another meanwhile are not written over: that is said, and the page reads them", async () => {
    const before = documentOf({ regions: ["DE-NW"] });
    const sent = vi.spyOn(api, "editDocument").mockRejectedValueOnce(new ApiError("server", 409, "metadata_changed", "Changed.", { now: { regions: ["DE-HE"] } }));
    const wrapper = mount(DocumentMetaForm, { props: { document: before }, attachTo: document.body });
    const box = (code: string) => wrapper.get<HTMLInputElement>(`input[value="${code}"]`);
    await box("DE-BY").setValue(true);
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain("Jemand hat die Angaben inzwischen geändert.");
    expect(wrapper.emitted("changed")).toHaveLength(1);
    // read again, what was ticked stays, and is sent against what stands there now
    await wrapper.setProps({ document: { ...before, regions: ["DE-HE"] } });
    sent.mockResolvedValue({ ...before, regions: ["DE-NW", "DE-BY"] });
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(sent).toHaveBeenLastCalledWith("d1", { regions: ["DE-BY", "DE-NW"] }, { regions: ["DE-HE"] });
    wrapper.unmount();
  });
});
