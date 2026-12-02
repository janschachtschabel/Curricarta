import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import DocumentAssessments from "@/components/DocumentAssessments.vue";
import DocumentRules from "@/components/DocumentRules.vue";
import DocumentScope from "@/components/DocumentScope.vue";
import { t } from "@/i18n/de";

import { ASSESSMENT_FORM, LVL, assessmentsOf, examWithPart } from "./assessmentFixtures";
import { violations } from "./axe";
import { rulesOf } from "./ruleFixtures";
import { SCOPE_FORM, specificationsOf } from "./scopeFixtures";

// A draft typed in a form of the page's editor sections stays, in words, where the document closes under it (plan
// M3a L): on the form's own save, or as the section is read again.
let shown: VueWrapper | null = null;

type Closed = "frozen" | "job_open" | null;

interface Case {
  name: string;
  /** Mount the section, its form open with a draft in it. */
  draft: () => Promise<VueWrapper>;
  /** The readings answer the document so from now on. */
  stands: (closed: Closed) => void;
  read: "getSpecifications" | "getRules" | "getAssessments"; // the section's reading
  refuse: (code: string) => void;
  form: string;
  /** The draft as it is kept: each changed field with its words. */
  kept: [label: string, text: string][];
}

async function section(mounted: VueWrapper): Promise<VueWrapper> {
  shown = mounted;
  await flushPromises();
  return mounted;
}
const PROPS = { documentId: "d1", sector: "school", refresh: 0 };
const ruleSection = () => section(mount(DocumentRules, { props: { documentId: "d1", refresh: 0 }, attachTo: document.body }));
const scopeSection = () => section(mount(DocumentScope, { props: PROPS, attachTo: document.body }));
const assessmentSection = () => section(mount(DocumentAssessments, { props: PROPS, attachTo: document.body }));

async function press(wrapper: VueWrapper, name: string): Promise<void> {
  const found = wrapper.findAll("button").find((one) => one.attributes("aria-label") === name || one.text() === name);
  if (!found) throw new Error(name);
  await found.trigger("click");
  await flushPromises();
}

const control = (wrapper: VueWrapper, label: string) => {
  const found = wrapper.findAll("form label").find((one) => one.text().startsWith(label));
  if (!found) throw new Error(label);
  return wrapper.get(`#${found.attributes("for")}`);
};

const rules = (closed: Closed) => vi.mocked(api.getRules).mockImplementation(() => Promise.resolve(rulesOf({ editable: !closed, closed })));
const scope = (closed: Closed) =>
  vi.mocked(api.getSpecifications).mockImplementation(() => Promise.resolve(specificationsOf({ editable: !closed, closed })));
const exams = (closed: Closed) => assessmentsOf({ assessments: examWithPart(), editable: !closed, closed });
const assessments = (closed: Closed) => vi.mocked(api.getAssessments).mockImplementation(() => Promise.resolve(exams(closed)));
const refusal = (code: string) => new ApiError("server", 409, code, code);
const RULE = "documents.page.rules.fields";
const ASSESSMENT = "documents.page.assessments.fields";

const CASES: Case[] = [
  {
    name: "a specification's title and field",
    draft: async () => {
      const wrapper = await scopeSection();
      await control(wrapper, t("documents.page.scope.title")).setValue("Chemie");
      return wrapper;
    },
    stands: scope,
    read: "getSpecifications",
    refuse: (code) => void vi.spyOn(api, "editSpecification").mockRejectedValue(refusal(code)),
    form: ".specification-form",
    kept: [[t("documents.page.scope.title"), "Chemie"]],
  },
  {
    name: "a rule",
    draft: async () => {
      const wrapper = await ruleSection();
      await wrapper.get(".rules__edit").trigger("click");
      await control(wrapper, t(`${RULE}.max_count`)).setValue("4");
      await control(wrapper, t(`${RULE}.amount_unit`)).setValue("");
      await wrapper.get("[data-test=targets-offered] input").setValue(true);
      return wrapper;
    },
    stands: rules,
    read: "getRules",
    refuse: (code) => void vi.spyOn(api, "editRule").mockRejectedValue(refusal(code)),
    form: ".rule-form",
    kept: [
      [t(`${RULE}.max_count`), "4"],
      [t(`${RULE}.amount_unit`), t("documents.tree.conflict.empty")],
      [t(`${RULE}.applies_to`), "Physik"],
    ],
  },
  {
    name: "a new rule",
    draft: async () => {
      const wrapper = await ruleSection();
      await wrapper.get(".rules__add").trigger("click");
      await control(wrapper, t(`${RULE}.kind`)).setValue("completion");
      await control(wrapper, t(`${RULE}.verbatim`)).setValue("Drei Module.");
      await control(wrapper, t(`${RULE}.page`)).setValue("4");
      return wrapper;
    },
    stands: rules,
    read: "getRules",
    refuse: (code) => void vi.spyOn(api, "addRule").mockRejectedValue(refusal(code)),
    form: ".rule-new",
    kept: [
      [t(`${RULE}.kind`), t("documents.page.rules.kinds.completion")],
      [t(`${RULE}.verbatim`), "Drei Module."],
      [t(`${RULE}.page`), "4"],
    ],
  },
  {
    name: "an assessment",
    draft: async () => {
      const wrapper = await assessmentSection();
      await press(wrapper, t("documents.page.assessments.editNamed", { title: "Abschlussprüfung" }));
      await control(wrapper, t(`${ASSESSMENT}.duration_minutes`)).setValue("180");
      await control(wrapper, t(`${ASSESSMENT}.graded`)).setValue("no");
      await control(wrapper, t(`${ASSESSMENT}.parent_id`)).setValue("n1");
      return wrapper;
    },
    stands: assessments,
    read: "getAssessments",
    refuse: (code) => void vi.spyOn(api, "editAssessment").mockRejectedValue(refusal(code)),
    form: ".assessment-form",
    kept: [
      [t(`${ASSESSMENT}.parent_id`), "LF 1 Optik"],
      [t(`${ASSESSMENT}.duration_minutes`), "180"],
      [t(`${ASSESSMENT}.graded`), t("documents.page.assessments.no")],
    ],
  },
  {
    name: "a new assessment",
    draft: async () => {
      const wrapper = await assessmentSection();
      await press(wrapper, t("documents.page.assessments.add"));
      await control(wrapper, t(`${ASSESSMENT}.parent_id`)).setValue("s1");
      await control(wrapper, t(`${ASSESSMENT}.assessment_kind`)).setValue("https://w3id.org/wlo/curriculum/vocab#ak_exam");
      await control(wrapper, t(`${ASSESSMENT}.label`)).setValue("Klausur");
      return wrapper;
    },
    stands: assessments,
    read: "getAssessments",
    refuse: (code) => void vi.spyOn(api, "addAssessment").mockRejectedValue(refusal(code)),
    form: ".assessment-form",
    kept: [
      [t(`${ASSESSMENT}.parent_id`), "Physik"],
      [t(`${ASSESSMENT}.assessment_kind`), "Prüfung"],
      [t(`${ASSESSMENT}.label`), "Klausur"],
    ],
  },
];

const KEPT = ".closed-draft";

function keptOf(wrapper: VueWrapper): [string, string][] {
  const kept = wrapper.get(KEPT);
  const texts = kept.findAll("dd").map((one) => one.text());
  return kept.findAll("dt").map((one, at) => [one.text(), texts[at] ?? ""]);
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "getForm").mockImplementation((sector) => Promise.resolve(sector === "school" ? ASSESSMENT_FORM : SCOPE_FORM));
  vi.spyOn(api, "getRules");
  vi.spyOn(api, "getSpecifications");
  vi.spyOn(api, "getAssessments");
  rules(null);
  scope(null);
  assessments(null);
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
});

describe.each(CASES)("a draft of $name", ({ draft, stands, read, refuse, form, kept }) => {
  it("stays in words, under why, where its own save finds the document closed", async () => {
    const wrapper = await draft();
    refuse("frozen");
    stands("frozen");

    await wrapper.get(form).trigger("submit");
    await flushPromises();

    expect(api[read]).toHaveBeenCalledTimes(2);
    expect(wrapper.get(`${KEPT} [role=alert]`).text()).toContain(t("refusals.frozen"));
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
    expect(wrapper.get(`${KEPT} [role=alert]`).text()).toContain(t("refusals.job_open"));
    expect(keptOf(wrapper)).toEqual(kept);

    stands(null);
    await wrapper.setProps({ refresh: 2 });
    await flushPromises();
    expect(wrapper.find(KEPT).exists()).toBe(false);
    expect(wrapper.find(form).exists()).toBe(true);
    expect(wrapper.emitted("dirty")?.at(-1)).toEqual([true]);
  });

  it("goes on as a form where the document is open again as the refusal is read about", async () => {
    const wrapper = await draft();
    refuse("job_open");

    await wrapper.get(form).trigger("submit");
    await flushPromises();

    expect(wrapper.find(KEPT).exists()).toBe(false);
    expect(wrapper.find(form).exists()).toBe(true);
    expect(wrapper.emitted("dirty")?.at(-1)).toEqual([true]);
  });
});

// closed for another reason than the document's state: no form of its sector, its content hidden meanwhile
describe.each(["no_form", "file_hidden"])("a refusal %s", (code) => {
  it.each(CASES)("on saving $name has the section read again, the draft kept while the reading fails", async ({ draft, read, refuse, form, kept }) => {
    const wrapper = await draft();
    refuse(code);
    vi.mocked(api[read] as () => Promise<unknown>).mockImplementation(() => Promise.reject(new ApiError("server", 403, "file_hidden", "hidden")));

    await wrapper.get(form).trigger("submit");
    await flushPromises();

    expect(api[read]).toHaveBeenCalledTimes(2);
    expect(wrapper.get(`${KEPT} [role=alert]`).text()).toContain(t(`refusals.${code as "no_form" | "file_hidden"}`));
    expect(keptOf(wrapper)).toEqual(kept);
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
  it("goes as the document closes: nothing is kept", async () => {
    const wrapper = await ruleSection();
    await wrapper.get(".rules__edit").trigger("click");
    rules("frozen");

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    expect(wrapper.find("form").exists()).toBe(false);
    expect(wrapper.find(KEPT).exists()).toBe(false);
  });
});
