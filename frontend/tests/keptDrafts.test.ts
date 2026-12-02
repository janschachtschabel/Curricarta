import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";

import { LVL, assessmentsOf } from "./assessmentFixtures";
import { violations } from "./axe";
import { CASES, KEPT, assessmentSection, dropDrafts, keptOf, prepareDrafts, refusal, ruleSection, rules } from "./draftCases";
import { rulesOf } from "./ruleFixtures";
import { specificationsOf } from "./scopeFixtures";

// A draft typed in a form of the page's editor sections stays, in words, where the document closes under it (plan
// M3a L): on the form's own save, or as the section is read again.
beforeEach(prepareDrafts);
afterEach(dropDrafts);

describe.each(CASES)("a draft of $name", ({ draft, stands, read, refuse, form, kept }) => {
  it("stays in words, under why, where its own save finds the document closed", async () => {
    const wrapper = await draft();
    refuse("frozen");
    stands("frozen");

    await wrapper.get(form).trigger("submit");
    await flushPromises();

    expect(api[read]).toHaveBeenCalledTimes(2);
    expect(wrapper.get(`${KEPT} [role=alert]`).text()).toContain(t("refusals.frozen"));
    expect(wrapper.get("[data-test=closing-said]").text()).toBe(""); // the alert says it
    expect(keptOf(wrapper)).toEqual(kept);
    expect(wrapper.find(`${form} input`).exists()).toBe(false);
    expect(document.activeElement).toBe(wrapper.get(KEPT).element);
    expect(wrapper.emitted("dirty")?.at(-1)).toEqual([true]);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("stays where a reading finds the document closed, and is a form again once it is open", async () => {
    const wrapper = await draft();
    stands("job_open");

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();
    // the section says it, once: an alert for each draft would say it as often
    const note = wrapper.get("[data-test$=read-only]").text();
    expect(wrapper.get("[data-test=closing-said]").text()).toBe(note);
    expect(wrapper.get("[data-test=closing-said]").attributes("role")).toBe("status");
    expect(wrapper.get(`${KEPT} .field__error`).text()).toContain(t("refusals.job_open"));
    expect(wrapper.find(`${KEPT} [role=alert]`).exists()).toBe(false);
    expect(wrapper.get(KEPT).attributes("aria-label")).toContain(wrapper.get(`${KEPT} h4`).text());
    expect(keptOf(wrapper)).toEqual(kept);

    stands(null);
    await wrapper.setProps({ refresh: 2 });
    await flushPromises();
    expect(wrapper.find(KEPT).exists()).toBe(false);
    expect(wrapper.get("[data-test=closing-said]").text()).toBe("");
    expect(wrapper.find(form).exists()).toBe(true);
    expect(wrapper.emitted("dirty")?.at(-1)).toEqual([true]);
  });

});

// closed for another reason than the document's state: no form of its sector, its content hidden meanwhile
describe.each(["no_form", "file_hidden"])("a refusal %s", (code) => {
  it.each(CASES)("on saving $name has the section read again, the draft kept while the reading fails, nothing else to change", async ({ draft, read, refuse, form, kept }) => {
    const wrapper = await draft();
    refuse(code);
    vi.mocked(api[read] as () => Promise<unknown>).mockImplementation(() => Promise.reject(new ApiError("server", 403, "file_hidden", "hidden")));

    await wrapper.get(form).trigger("submit");
    await flushPromises();

    expect(api[read]).toHaveBeenCalledTimes(2);
    // the reading is the later word
    expect(wrapper.get(`${KEPT} [role=alert]`).text()).toContain(t("refusals.file_hidden"));
    expect(keptOf(wrapper)).toEqual(kept);
    expect(wrapper.findAll("form, input, button:not([data-test=retry])")).toHaveLength(0);
  });
});

describe("what a form changes gone meanwhile", () => {
  it.each([
    ["a specification", 0, "no_specification", t("documents.page.scope.gone")],
    ["a rule", 1, "no_rule", t("documents.page.rules.gone")],
    ["an assessment", 3, "no_assessment", t("documents.page.assessments.gone")],
  ] as const)("is said - %s -, the list read again and no form left", async (_name, at, code, words) => {
    const { draft, read, refuse, form } = CASES[at];
    const wrapper = await draft();
    refuse(code);
    vi.mocked(api[read] as () => Promise<unknown>).mockResolvedValue({ ...specificationsOf(), ...rulesOf(), ...assessmentsOf(), specifications: [], rules: [] });

    await wrapper.get(form).trigger("submit");
    await flushPromises();

    expect(api[read]).toHaveBeenCalledTimes(2);
    expect(wrapper.find(form).exists()).toBe(false);
    expect(wrapper.find(KEPT).exists()).toBe(false);
    expect(wrapper.findAll("[role=status]").map((one) => one.text())).toContain(words);
    expect(wrapper.emitted("dirty")?.at(-1)).toEqual([false]);
    if (read === "getAssessments") expect(wrapper.find(".assessments__add").exists()).toBe(true);
  });

  it("is said of an assessment whose levels are saved", async () => {
    const wrapper = await assessmentSection();
    vi.spyOn(api, "setAssessmentValues").mockRejectedValue(refusal("no_assessment"));

    await wrapper.get(".value-section__add").trigger("click");
    await wrapper.get(".value-section select").setValue(LVL + "grade-2");
    await wrapper.get(".value-section form").trigger("submit");
    await flushPromises();

    expect(wrapper.get(".assessments__status").text()).toBe(t("documents.page.assessments.gone"));
    expect(api.getAssessments).toHaveBeenCalledTimes(2);
  });
});

describe("a form without a draft", () => {
  it("goes as the document closes: nothing is kept, nothing said", async () => {
    const wrapper = await ruleSection();
    await wrapper.get(".rules__edit").trigger("click");
    rules("frozen");

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    expect(wrapper.find("form").exists()).toBe(false);
    expect(wrapper.find(KEPT).exists()).toBe(false);
    expect(wrapper.get("[data-test=closing-said]").text()).toBe("");
  });
});
