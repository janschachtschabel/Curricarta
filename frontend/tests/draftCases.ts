// The forms of the page's editor sections, each with a draft in it, as the tests of what becomes of a draft open them.
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import DocumentAssessments from "@/components/DocumentAssessments.vue";
import DocumentRules from "@/components/DocumentRules.vue";
import DocumentScope from "@/components/DocumentScope.vue";
import { t } from "@/i18n/de";

import { ASSESSMENT_FORM, assessmentsOf, examWithPart } from "./assessmentFixtures";
import { rulesOf } from "./ruleFixtures";
import { SCOPE_FORM, specificationsOf } from "./scopeFixtures";

let shown: VueWrapper | null = null;

export type Closed = "frozen" | "job_open" | null;

export interface Case {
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
export const PROPS = { documentId: "d1", sector: "school", refresh: 0 };
export const ruleSection = () => section(mount(DocumentRules, { props: { documentId: "d1", refresh: 0 }, attachTo: document.body }));
export const scopeSection = () => section(mount(DocumentScope, { props: PROPS, attachTo: document.body }));
export const assessmentSection = () => section(mount(DocumentAssessments, { props: PROPS, attachTo: document.body }));

export async function press(wrapper: VueWrapper, name: string): Promise<void> {
  const found = wrapper.findAll("button").find((one) => one.attributes("aria-label") === name || one.text() === name);
  if (!found) throw new Error(name);
  await found.trigger("click");
  await flushPromises();
}

export const control = (wrapper: VueWrapper, label: string) => {
  const found = wrapper.findAll("form label").find((one) => one.text().startsWith(label));
  if (!found) throw new Error(label);
  return wrapper.get(`#${found.attributes("for")}`);
};

export const rules = (closed: Closed) => vi.mocked(api.getRules).mockImplementation(() => Promise.resolve(rulesOf({ editable: !closed, closed })));
export const scope = (closed: Closed) =>
  vi.mocked(api.getSpecifications).mockImplementation(() => Promise.resolve(specificationsOf({ editable: !closed, closed })));
export const exams = (closed: Closed) => assessmentsOf({ assessments: examWithPart(), editable: !closed, closed });
export const assessments = (closed: Closed) => vi.mocked(api.getAssessments).mockImplementation(() => Promise.resolve(exams(closed)));
export const refusal = (code: string) => new ApiError("server", 409, code, code);
const RULE = "documents.page.rules.fields";
const ASSESSMENT = "documents.page.assessments.fields";

export const CASES: Case[] = [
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

export const KEPT = ".closed-draft";

export function keptOf(wrapper: VueWrapper): [string, string][] {
  const kept = wrapper.get(KEPT);
  const texts = kept.findAll("dd").map((one) => one.text());
  return kept.findAll("dt").map((one, at) => [one.text(), texts[at] ?? ""]);
}

/** The sections' readings answered, the document open: before each test. */
export function prepareDrafts(): void {
  vi.restoreAllMocks();
  vi.spyOn(api, "getForm").mockImplementation((sector) => Promise.resolve(sector === "school" ? ASSESSMENT_FORM : SCOPE_FORM));
  vi.spyOn(api, "getRules");
  vi.spyOn(api, "getSpecifications");
  vi.spyOn(api, "getAssessments");
  rules(null);
  scope(null);
  assessments(null);
}

/** What was mounted taken down: after each test. */
export function dropDrafts(): void {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
}
