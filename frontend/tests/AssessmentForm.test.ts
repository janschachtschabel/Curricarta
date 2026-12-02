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
