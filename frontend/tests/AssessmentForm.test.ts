import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import DocumentAssessments from "@/components/DocumentAssessments.vue";
import { t } from "@/i18n/de";

import { ASSESSMENT_FORM, assessmentOf, assessmentsOf } from "./assessmentFixtures";
import { violations } from "./axe";

// An assessment's form in its section (plan M3a L): what another stored meanwhile, what it assesses, and a draft
// closed over.
let shown: VueWrapper | null = null;

/** The section with the form of "Abschlussprüfung" open. */
async function opened(): Promise<VueWrapper> {
  shown = mount(DocumentAssessments, { props: { documentId: "d1", sector: "vocational", refresh: 0 }, attachTo: document.body });
  await flushPromises();
  await press(t("documents.page.assessments.editNamed", { title: "Abschlussprüfung" }));
  return shown;
}

async function press(name: string): Promise<void> {
  const found = shown?.findAll("button").find((one) => one.attributes("aria-label") === name || one.text() === name);
  if (!found) throw new Error(name);
  await found.trigger("click");
  await flushPromises();
}

const form = () => (shown as VueWrapper).get("form.assessment-form");
function control(key: string) {
  const label = t(`documents.page.assessments.fields.${key}`);
  const found = form().findAll("label").find((one) => one.text() === label);
  if (!found) throw new Error(label);
  return (shown as VueWrapper).get<HTMLInputElement>(`#${found.attributes("for")}`);
}
/** The box of the row `label` among those the assessment may assess. */
function target(label: string): HTMLInputElement {
  const found = [...form().element.querySelectorAll("fieldset label")].find((one) => one.textContent?.trim() === label);
  if (!found) throw new Error(label);
  const box = found.querySelector("input") ?? document.getElementById(found.getAttribute("for") ?? "");
  return box as HTMLInputElement;
}
async function submit(): Promise<void> {
  await form().trigger("submit");
  await flushPromises();
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "getAssessments").mockImplementation(() => Promise.resolve(assessmentsOf({ assessments: [assessmentOf()] })));
  vi.spyOn(api, "getForm").mockResolvedValue(ASSESSMENT_FORM);
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
});

const stale = (current: api.Assessment) => new ApiError("server", 409, "stale_revision", "Changed.", { current });

describe("a draft cancelled", () => {
  const cancel = () => press(t("documents.page.assessments.cancel"));
  const answer = async (which: "cancel" | "confirm") => {
    document.querySelector<HTMLElement>(`[data-test=${which}]`)?.click();
    await flushPromises();
  };

  it("is asked about first: kept on the one answer, dropped on the other, nothing sent", async () => {
    const edited = vi.spyOn(api, "editAssessment");
    const wrapper = await opened();
    await control("label").setValue("Meine");

    await cancel();
    expect(document.body.textContent).toContain(t("documents.page.assessments.discardMessage"));
    await answer("cancel");
    expect(control("label").element.value).toBe("Meine");

    await cancel();
    await answer("confirm");
    expect(wrapper.find("form.assessment-form").exists()).toBe(false);
    expect(document.activeElement?.getAttribute("aria-label")).toBe(t("documents.page.assessments.editNamed", { title: "Abschlussprüfung" }));
    expect(edited).not.toHaveBeenCalled();
  });

  it("is not asked about where nothing changed", async () => {
    const wrapper = await opened();

    await cancel();
    expect(document.querySelector("[data-test=confirm]")).toBeNull();
    expect(wrapper.find("form.assessment-form").exists()).toBe(false);
  });
});

describe("what an assessment assesses", () => {
  it("is found by a search that puts few boxes on the page, with its hint and a problem tied to the search", async () => {
    const nodes = Array.from({ length: 60 }, (_, index) => ({ kind: "node" as const, id: `n${index}`, label: `LF ${index}` }));
    vi.mocked(api.getAssessments).mockResolvedValue(assessmentsOf({ assessments: [assessmentOf()], choices: nodes }));
    vi.spyOn(api, "editAssessment").mockRejectedValue(
      new ApiError("server", 422, "invalid_field", "Not one.", { field: "targets[0]", problem: "unknown" }),
    );
    await opened();
    const search = form().get<HTMLInputElement>("input[type=search]");

    expect(form().findAll("[data-test=targets-offered] input")).toHaveLength(20);
    expect(form().findAll("[data-test=targets-offered] input").length + form().findAll("[data-test=targets-chosen] input").length).toBe(20);
    expect(form().text()).toContain(t("documents.page.rules.moreMatch", { count: 40 }));
    await search.setValue("LF 59");
    target("LF 59").click();
    await flushPromises();
    await submit();

    const described = (search.attributes("aria-describedby") ?? "").split(" ").map((id) => document.getElementById(id)?.textContent?.trim());
    expect(described).toContain(t("documents.page.assessments.hints.targets"));
    expect(form().findAll("input[type=search]").length).toBe(1);
    expect(search.attributes("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(search.element);
    expect(await violations(form().html())).toEqual([]);
  });

  it("says that the outline has nothing to choose from", async () => {
    vi.mocked(api.getAssessments).mockResolvedValue(assessmentsOf({ assessments: [assessmentOf()], choices: [] }));
    await opened();

    expect(form().text()).toContain(t("documents.page.assessments.noChoices"));
    expect(form().text()).not.toContain(t("documents.page.rules.noMatch"));
  });
});

describe("an assessment changed meanwhile", () => {
  it("shows as it stands, in the list and in each field the draft left; the second save sends the draft's own alone", async () => {
    const current = assessmentOf({ revision: 3, label: "Neu", weight_percent: 40, targets: [{ kind: "node", id: "n1", label: "LF 1 Optik" }] });
    const edited = vi.spyOn(api, "editAssessment").mockRejectedValueOnce(stale(current)).mockResolvedValue(assessmentOf({ revision: 4 }));
    await opened();
    await control("label").setValue("Meine");
    await control("duration_minutes").setValue("180");

    await submit();
    const facts = (shown as VueWrapper).get(".assessment__body .facts").text();
    for (const words of ["LF 1 Optik", "40 %"]) expect(facts).toContain(words);
    expect((shown as VueWrapper).get(".assessment h3").text()).toContain("Neu");
    expect(form().get("[role=alert]").text()).toContain(t("documents.page.assessments.changedMeanwhile"));
    expect(control("label").element.value).toBe("Meine");
    expect(control("weight_percent").element.value).toBe("40");
    expect(target("LF 1 Optik").checked).toBe(true);
    expect(await violations(form().html())).toEqual([]);

    await submit();
    expect(edited).toHaveBeenLastCalledWith("a1", 3, { label: "Meine", duration_minutes: 180 });
  });

  it("keeps the entry where the other made it a part of another: it goes there as the form closes", async () => {
    const other = assessmentOf({ id: "a9", label: "Zweite", position: 2 });
    vi.mocked(api.getAssessments).mockImplementation(() => Promise.resolve(assessmentsOf({ assessments: [assessmentOf(), other] })));
    const current = assessmentOf({ revision: 3, parent_kind: "assessment", parent_id: "a9" });
    const edited = vi.spyOn(api, "editAssessment").mockRejectedValueOnce(stale(current)).mockResolvedValue({ ...current, revision: 4 });
    await opened();
    await control("label").setValue("Meine");

    await submit();
    expect(control("label").element.value).toBe("Meine");
    expect(form().get("[role=alert]").text()).toContain(t("documents.page.assessments.changedMeanwhile"));
    expect(control("parent_id").element.value).toBe("a9");
    // a reading does not move it under the form either
    vi.mocked(api.getAssessments).mockImplementation(() => Promise.resolve(assessmentsOf({ assessments: [current, other] })));
    await (shown as VueWrapper).setProps({ refresh: 1 });
    await flushPromises();
    expect(control("label").element.value).toBe("Meine");
    expect((shown as VueWrapper).emitted("dirty")?.at(-1)).toEqual([true]);

    await submit();
    expect(edited).toHaveBeenLastCalledWith("a1", 3, { label: "Meine" });
    expect((shown as VueWrapper).get(".assessment__parts").text()).toContain("Abschlussprüfung");
  });

  it("stands as the refusal gave it though a reading asked before answers with the older", async () => {
    let answer: (read: api.Assessments) => void = () => undefined;
    await opened();
    vi.mocked(api.getAssessments).mockImplementation(() => new Promise((resolve) => (answer = resolve)));
    await (shown as VueWrapper).setProps({ refresh: 1 });
    vi.spyOn(api, "editAssessment").mockRejectedValue(stale(assessmentOf({ revision: 3, weight_percent: 40 })));
    await control("label").setValue("Meine");
    await submit();

    answer(assessmentsOf({ assessments: [assessmentOf()] }));
    await flushPromises();

    expect((shown as VueWrapper).get(".assessment__body .facts").text()).toContain("40 %");
  });

  it("keeps what the draft assesses where both changed it, the stored ones in the list", async () => {
    const current = assessmentOf({ revision: 3, targets: [{ kind: "node", id: "n1", label: "LF 1 Optik" }] });
    const edited = vi.spyOn(api, "editAssessment").mockRejectedValueOnce(stale(current)).mockResolvedValue(assessmentOf({ revision: 4 }));
    await opened();
    target("LF 2 Mechanik").click();
    await flushPromises();

    await submit();
    expect((shown as VueWrapper).get(".assessment__body .facts").text()).toContain("LF 1 Optik");
    expect(target("LF 2 Mechanik").checked).toBe(true);
    expect(target("LF 1 Optik").checked).toBe(false);

    await submit();
    expect(edited).toHaveBeenLastCalledWith("a1", 3, { targets: ["n2"] });
  });

  it("goes on showing a chosen target that is offered no more, under its words, to be taken out", async () => {
    const edited = vi.spyOn(api, "editAssessment").mockResolvedValue(assessmentOf({ revision: 2 }));
    const wrapper = await opened();
    target("LF 1 Optik").click();
    await flushPromises();
    target("LF 2 Mechanik").click();
    await flushPromises();
    const left = assessmentsOf({ assessments: [assessmentOf()] });
    vi.mocked(api.getAssessments).mockResolvedValue({ ...left, choices: left.choices.filter((one) => one.id !== "n1") });

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();
    const gone = t("documents.page.rules.offeredNoMore", { label: "LF 1 Optik" });
    expect(target(gone).checked).toBe(true);
    expect(form().findAll("[data-test=targets-offered] label").map((one) => one.text())).not.toContain("LF 1 Optik");
    target(gone).click();
    await flushPromises();

    await submit();
    expect(edited).toHaveBeenLastCalledWith("a1", 1, { targets: ["n2"] });
  });

  it("is taken in under an open form as the section is read again", async () => {
    const edited = vi.spyOn(api, "editAssessment").mockResolvedValue(assessmentOf({ revision: 4 }));
    const wrapper = await opened();
    await control("duration_minutes").setValue("180");
    const now = assessmentOf({ revision: 2, label: "Neu" });
    vi.mocked(api.getAssessments).mockImplementation(() => Promise.resolve(assessmentsOf({ assessments: [now] })));

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();
    expect(control("label").element.value).toBe("Neu");
    expect(control("duration_minutes").element.value).toBe("180");

    await submit();
    expect(edited).toHaveBeenLastCalledWith("a1", 2, { duration_minutes: 180 });
  });
});
