import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { partsOf, subtreeOf } from "@/assessmentWords";
import DocumentAssessments from "@/components/DocumentAssessments.vue";
import { t } from "@/i18n/de";

import { ASSESSMENT_FORM, LVL, assessmentOf, assessmentsOf, examWithPart } from "./assessmentFixtures";

// Where the assessments are listed while a form is open or a draft held (plan M3a L): each where it was.
const at = (id: string, parent: string, more: Partial<api.Assessment> = {}) =>
  assessmentOf({ id, label: id, parent_kind: parent ? "assessment" : "specification", parent_id: parent || "s1", ...more });

afterEach(() => {
  document.body.innerHTML = "";
});

describe("assessments held where they are listed", () => {
  it("keep their place, and go to the top where the one they were a part of is gone: none leaves the list", () => {
    // before P > A > B; then B made a top, A put under B, P taken away
    const held = new Map([["p", ""], ["a", "p"], ["b", "a"]]);
    const parts = partsOf([at("b", ""), at("a", "b")], held);

    expect((parts.get("") ?? []).map((one) => one.id)).toEqual(["a"]);
    expect(subtreeOf("a", parts)).toEqual(new Set(["a", "b"]));
  });
});

describe("a taking away while a draft holds the places", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api, "getForm").mockResolvedValue(ASSESSMENT_FORM);
    vi.spyOn(api, "getAssessments").mockResolvedValue(assessmentsOf({ assessments: examWithPart() }));
    vi.spyOn(api, "dropAssessment").mockResolvedValue(undefined as never);
  });

  it("counts the parts as they are: one moved out meanwhile is none, and stays", async () => {
    const wrapper = mount(DocumentAssessments, { props: { documentId: "d1", sector: "school", refresh: 0 }, attachTo: document.body });
    await flushPromises();
    const part = wrapper.get(".assessment__parts .value-section");
    await part.get(".value-section__add").trigger("click");
    await part.findAll("select").at(-1)?.setValue(LVL + "grade-2");
    const [exam, moved] = examWithPart();
    const out = { ...moved, parent_kind: "specification" as const, parent_id: "s1", revision: 2 };
    vi.mocked(api.getAssessments).mockResolvedValue(assessmentsOf({ assessments: [exam, out] }));
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    const drop = wrapper.findAll("button").find((one) => one.attributes("aria-label") === t("documents.page.assessments.dropNamed", { title: "Abschlussprüfung" }));
    await drop?.trigger("click");
    expect(document.querySelector("[role=dialog]")?.textContent).toContain(
      t("documents.page.assessments.dropMessage", { title: "Abschlussprüfung", parts: 0 }),
    );
    vi.mocked(api.getAssessments).mockResolvedValue(assessmentsOf({ assessments: [out] }));
    document.querySelector<HTMLElement>("[role=dialog] [data-test=confirm]")?.click();
    await flushPromises();

    expect(wrapper.text()).toContain("Teil 1");
    wrapper.unmount();
  });
});
