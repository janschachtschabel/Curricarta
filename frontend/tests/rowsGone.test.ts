import { flushPromises, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { t } from "@/i18n/de";

import { LVL, assessmentsOf } from "./assessmentFixtures";
import { CASES, KEPT, assessmentSection, assessments, dropDrafts, prepareDrafts, press, refusal, ruleSection, rules, scopeSection } from "./draftCases";
import { rulesOf } from "./ruleFixtures";
import { specificationsOf } from "./scopeFixtures";

// A row whose form is open gone by a reading of its section, and forms as their document closes (plan M3a L).
beforeEach(prepareDrafts);
afterEach(dropDrafts);

const NONE = { getSpecifications: () => specificationsOf({ specifications: [] }), getRules: () => rulesOf({ rules: [] }), getAssessments: () => assessmentsOf() };
const said = (wrapper: VueWrapper) => wrapper.findAll("[role=status]").map((one) => one.text());

describe.each([
  ["a specification", 0, "scope"],
  ["a rule", 1, "rules"],
  ["an assessment", 3, "assessments"],
] as const)("%s with a draft, gone by a reading", (_name, at, section) => {
  const { draft, stands, read, form } = CASES[at];

  it.each([false, true])("is said, its form away and the keyboard at the section's heading (kept while closed: %s)", async (closed) => {
    const wrapper = await draft();
    if (closed) {
      stands("job_open");
      await wrapper.setProps({ refresh: 1 });
      await flushPromises();
      wrapper.get<HTMLElement>(KEPT).element.focus();
    } else {
      wrapper.get<HTMLElement>(`${form} button[type=submit]`).element.focus();
    }
    vi.mocked(api[read] as () => Promise<unknown>).mockResolvedValue(NONE[read]());

    await wrapper.setProps({ refresh: 2 });
    await flushPromises();

    expect(wrapper.find(form).exists()).toBe(false);
    expect(wrapper.find(KEPT).exists()).toBe(false);
    expect(said(wrapper)).toContain(t(`documents.page.${section}.gone`));
    expect(wrapper.emitted("dirty")?.at(-1)).toEqual([false]);
    expect(document.activeElement).toBe(wrapper.get("h2").element);
  });
});

describe("an assessment gone by a reading", () => {
  it("leaves the section's buttons: another may be added", async () => {
    const wrapper = await assessmentSection();
    await press(wrapper, t("documents.page.assessments.editNamed", { title: "Abschlussprüfung" }));
    expect(wrapper.find(".assessments__add").exists()).toBe(false);
    vi.mocked(api.getAssessments).mockResolvedValue(assessmentsOf());

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    expect(said(wrapper)).toContain(t("documents.page.assessments.gone"));
    expect(wrapper.find(".assessments__add").exists()).toBe(true);
  });

  it("is said where a draft of its levels goes with it; taken away here, only that is said", async () => {
    const wrapper = await assessmentSection();
    await wrapper.get(".value-section__add").trigger("click");
    await wrapper.get(".value-section select").setValue(LVL + "grade-2");
    vi.spyOn(api, "dropAssessment").mockResolvedValue(undefined as never);
    vi.mocked(api.getAssessments).mockResolvedValue(assessmentsOf());

    await press(wrapper, t("documents.page.assessments.dropNamed", { title: "Abschlussprüfung" }));
    document.querySelector<HTMLElement>("[role=dialog] [data-test=confirm]")?.click();
    await flushPromises();

    expect(said(wrapper)).toContain(t("documents.page.assessments.dropped", { title: "Abschlussprüfung" }));
    expect(said(wrapper)).not.toContain(t("documents.page.assessments.gone"));
  });
});

describe("a specification gone as its own save says", () => {
  it("takes the keyboard to the section's heading", async () => {
    const wrapper = await scopeSection();
    await wrapper.get(".specification-form input").setValue("Chemie");
    vi.spyOn(api, "editSpecification").mockRejectedValue(refusal("no_specification"));
    vi.mocked(api.getSpecifications).mockResolvedValue(specificationsOf({ specifications: [] }));
    wrapper.get<HTMLElement>(".specification-form button").element.focus();

    await wrapper.get(".specification-form").trigger("submit");
    await flushPromises();

    expect(document.activeElement).toBe(wrapper.get("h2").element);
  });
});

describe("a form without a draft", () => {
  it("goes as the document closes, and does not come back with the keyboard as it opens", async () => {
    const wrapper = await ruleSection();
    await wrapper.get(".rules__edit").trigger("click");
    await wrapper.get(".rules__add").trigger("click");
    const exams = await assessmentSection();
    await press(exams, t("documents.page.assessments.add"));

    for (const [at, closed] of (["job_open", null] as const).entries()) {
      rules(closed);
      assessments(closed);
      await wrapper.setProps({ refresh: at + 1 });
      await exams.setProps({ refresh: at + 1 });
      await flushPromises();
    }

    expect(wrapper.find("form.rule-form, form.rule-new").exists()).toBe(false);
    expect(exams.find("form.assessment-form").exists()).toBe(false);
    expect(wrapper.find(".rules__add").exists()).toBe(true);
    expect(exams.find(".assessments__add").exists()).toBe(true);
    wrapper.unmount();
  });
});
