import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { t } from "@/i18n/de";

import { assessmentOf, assessmentsOf, examWithPart } from "./assessmentFixtures";
import { CASES, KEPT, assessmentSection, control, dropDrafts, keptOf, prepareDrafts, press, ruleSection, rules, scopeSection } from "./draftCases";
import { ruleOf, rulesOf } from "./ruleFixtures";
import { specificationOf, specificationsOf } from "./scopeFixtures";

// A draft kept while the document was closed, as the document opens again, and a draft a reading goes on under
// (plan M3a L).
beforeEach(prepareDrafts);
afterEach(dropDrafts);

describe.each(CASES)("a draft of $name, the document open again", ({ draft, stands, refuse, form, kept }) => {
  it("at once, as its own refused save is read about, is a form that says it is not saved yet, the keyboard at its button", async () => {
    const wrapper = await draft();
    refuse("job_open");

    await wrapper.get(form).trigger("submit");
    await flushPromises();

    expect(wrapper.find(KEPT).exists()).toBe(false);
    expect(wrapper.find(`${form} [role=alert]`).exists()).toBe(false);
    expect(wrapper.get(`${form} > [role=status]`).text()).toBe(t("documents.page.reopened"));
    expect(document.activeElement).toBe(wrapper.get(`${form} button[type=submit]`).element);
    expect(wrapper.emitted("dirty")?.at(-1)).toEqual([true]);
  });

  it("on a later reading is so too", async () => {
    const wrapper = await draft();
    refuse("job_open");
    stands("job_open");
    await wrapper.get(form).trigger("submit");
    await flushPromises();
    expect(document.activeElement).toBe(wrapper.get(KEPT).element);
    expect(keptOf(wrapper)).toEqual(kept);

    stands(null);
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    expect(wrapper.find(`${form} [role=alert]`).exists()).toBe(false);
    expect(wrapper.get(`${form} > [role=status]`).text()).toBe(t("documents.page.reopened"));
    expect(document.activeElement).toBe(wrapper.get(`${form} button[type=submit]`).element);
  });

  it("leaves the keyboard where it is elsewhere", async () => {
    const wrapper = await draft();
    stands("job_open");
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();
    const elsewhere = document.createElement("button");
    document.body.append(elsewhere);
    elsewhere.focus();

    stands(null);
    await wrapper.setProps({ refresh: 2 });
    await flushPromises();

    expect(document.activeElement).toBe(elsewhere);
  });
});

describe.each([CASES[1], CASES[2], CASES[3]])("a question over a draft of $name", ({ draft, stands, form }) => {
  it("is not asked again as the document, closed under it, opens", async () => {
    const wrapper = await draft();
    const words: string[] = [t("documents.page.rules.cancel"), t("documents.page.rules.close"), t("documents.page.assessments.cancel")];
    await wrapper.findAll(`${form} button`).find((one) => words.includes(one.text()))?.trigger("click");
    expect(document.querySelector("[role=dialog]")).not.toBeNull();

    for (const [at, closed] of (["job_open", null] as const).entries()) {
      stands(closed);
      await wrapper.setProps({ refresh: at + 1 });
      await flushPromises();
    }

    expect(wrapper.find(form).exists()).toBe(true);
    expect(document.querySelector("[role=dialog]")).toBeNull();
  });
});

describe("a reading that changed a field the draft changes too", () => {
  it("is said at a specification's form", async () => {
    const wrapper = await scopeSection();
    await control(wrapper, t("documents.page.scope.title")).setValue("Chemie");
    vi.mocked(api.getSpecifications).mockResolvedValue(specificationsOf({ specifications: [specificationOf({ title: "Biologie", revision: 2 })] }));

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    expect(wrapper.get(".specification-form [role=alert]").text()).toContain(t("documents.page.scope.changedMeanwhile"));
  });

  it("is said at a rule's form, one of another field not", async () => {
    const wrapper = await ruleSection();
    await wrapper.get(".rules__edit").trigger("click");
    await control(wrapper, t("documents.page.rules.fields.max_count")).setValue("4");
    vi.mocked(api.getRules).mockResolvedValue(rulesOf({ rules: [ruleOf({ min_count: 1, revision: 2 })] }));
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();
    expect(wrapper.find(".rule-form [role=alert]").exists()).toBe(false);

    vi.mocked(api.getRules).mockResolvedValue(rulesOf({ rules: [ruleOf({ max_count: 3, revision: 3 })] }));
    await wrapper.setProps({ refresh: 2 });
    await flushPromises();
    expect(wrapper.get(".rule-form [role=alert]").text()).toContain(t("documents.page.rules.changedMeanwhile"));
  });

  it("stays said where the document closes before the next save, and opens again", async () => {
    const wrapper = await ruleSection();
    await wrapper.get(".rules__edit").trigger("click");
    await control(wrapper, t("documents.page.rules.fields.max_count")).setValue("4");
    const now = [ruleOf({ max_count: 3, revision: 2 })];
    for (const [at, closed] of ([null, "job_open", null] as const).entries()) {
      vi.mocked(api.getRules).mockResolvedValue(rulesOf({ rules: now, editable: !closed, closed }));
      await wrapper.setProps({ refresh: at + 1 });
      await flushPromises();
    }

    expect(wrapper.get(".rule-form [role=alert]").text()).toContain(t("documents.page.rules.changedMeanwhile"));
    expect(wrapper.get(".rule-form > [role=status]").text()).toBe(t("documents.page.reopened"));
  });

  it("is said at an assessment's form, also where the same reading opens the document", async () => {
    const wrapper = await assessmentSection();
    await press(wrapper, t("documents.page.assessments.editNamed", { title: "Abschlussprüfung" }));
    await control(wrapper, t("documents.page.assessments.fields.duration_minutes")).setValue("180");
    const answer = (more: object) => vi.mocked(api.getAssessments).mockResolvedValue(assessmentsOf({ assessments: examWithPart(), ...more }));
    answer({ editable: false, closed: "job_open" });
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    answer({ assessments: [assessmentOf({ duration_minutes: 90, revision: 2 })] });
    await wrapper.setProps({ refresh: 2 });
    await flushPromises();

    expect(wrapper.get(".assessment-form [role=alert]").text()).toContain(t("documents.page.assessments.changedMeanwhile"));
    expect(control(wrapper, t("documents.page.assessments.fields.duration_minutes")).element).toHaveProperty("value", "180");
  });
});

describe("a target chosen that is offered no more", () => {
  it("is kept in the draft under its last words", async () => {
    const wrapper = await assessmentSection();
    await press(wrapper, t("documents.page.assessments.editNamed", { title: "Abschlussprüfung" }));
    await wrapper.get("[data-test=targets-offered] input").setValue(true);
    await flushPromises();
    const left = assessmentsOf({ assessments: examWithPart(), editable: false, closed: "job_open" });
    vi.mocked(api.getAssessments).mockResolvedValue({ ...left, choices: [] });

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    expect(keptOf(wrapper)).toEqual([
      [t("documents.page.assessments.fields.targets"), t("documents.page.rules.offeredNoMore", { label: "LF 1 Optik" })],
    ]);
  });

  it("is so in a rule's, and named so in its form again", async () => {
    const wrapper = await ruleSection();
    await wrapper.get(".rules__edit").trigger("click");
    await wrapper.get("[data-test=targets-offered] input").setValue(true);
    await flushPromises();
    const gone = t("documents.page.rules.offeredNoMore", { label: "Physik" });
    vi.mocked(api.getRules).mockResolvedValue(rulesOf({ targets: [], editable: false, closed: "job_open" }));
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();
    expect(keptOf(wrapper)[0]?.[1]).toBe(gone);

    rules(null);
    vi.mocked(api.getRules).mockResolvedValue(rulesOf({ targets: [] }));
    await wrapper.setProps({ refresh: 2 });
    await flushPromises();
    expect(wrapper.get("[data-test=targets-chosen]").text()).toBe(gone);
  });
});
