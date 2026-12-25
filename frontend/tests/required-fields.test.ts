import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import AssessmentForm from "@/components/AssessmentForm.vue";
import BatchRelease from "@/components/BatchRelease.vue";
import PlacementItemForm from "@/components/PlacementItemForm.vue";
import ExtractionStart from "@/components/ExtractionStart.vue";
import FormFieldInput from "@/components/FormFieldInput.vue";
import ImportForm from "@/components/ImportForm.vue";
import RuleForm from "@/components/RuleForm.vue";
import RuleNew from "@/components/RuleNew.vue";
import UploadForm from "@/components/UploadForm.vue";
import { messages } from "@/i18n/de";
import { router } from "@/router";
import LoginView from "@/views/LoginView.vue";

import { assessmentsOf } from "./assessmentFixtures";
import { batchOf } from "./batchFixtures";
import { ruleOf, rulesOf } from "./ruleFixtures";
import { form_ } from "./treeFixtures";

// No form said which of its fields it needs to assistive technology (UI review m6)
describe("a required field", () => {
  it.each([
    ["the upload's file", () => mount(UploadForm), "#upload-file", "#upload-title"],
    ["the import's address", () => mount(ImportForm), "#import-url", "#import-title"],
    ["the sign-in's token", () => mount(LoginView, { global: { plugins: [router] } }), "#token", null],
    [
      "the extraction's sector",
      () => mount(ExtractionStart, { props: { sourceId: "s1", conversionId: "c1", country: null }, global: { plugins: [router] } }),
      "#extraction-sector",
      null,
    ],
    [
      "the cap of a batch",
      () => mount(BatchRelease, { props: { batch: batchOf(), busy: false, unknown: false, leastCap: null } }),
      "#batch-cap",
      null,
    ],
  ])("is said to be required: %s", (_what, render, required, optional) => {
    const wrapper = render();

    expect(wrapper.get(required).attributes("aria-required")).toBe("true");
    // one convention in every form: a required field says so in its label, a free one says nothing
    expect(wrapper.get(`label[for=${required.slice(1)}]`).text()).toMatch(/\(Pflichtfeld\)$/);
    if (optional) {
      expect(wrapper.get(optional).attributes("aria-required")).toBeUndefined();
      expect(wrapper.get(`label[for=${optional.slice(1)}]`).text()).not.toMatch(/\(|freiwillig/);
    }
    wrapper.unmount();
  });

  it("of a row's form is said to be required, one the form leaves free is not", () => {
    const fields = [...form_().node, ...form_().statement].filter((field) => !field.many);
    const required = fields.find((field) => field.required);
    const free = fields.find((field) => !field.required);
    expect(required && free, "the fixture holds both").toBeTruthy();

    for (const [field, expected] of [
      [required, "true"],
      [free, undefined],
    ] as const) {
      if (!field) continue;
      const wrapper = mount(FormFieldInput, { props: { field, values: field.values ?? [], modelValue: "" } });
      expect(wrapper.get("input, select, textarea").attributes("aria-required"), field.key).toBe(expected);
      wrapper.unmount();
    }
  });

  it("of a rule is its kind and wording, a new rule's its page too; its values and links are free", () => {
    const rules = rulesOf();
    for (const wrapper of [mount(RuleForm, { props: { rule: ruleOf(), rules } }), mount(RuleNew, { props: { documentId: "d1", read: rules } })]) {
      const required = wrapper.findAll("[aria-required=true]").map((control) => wrapper.get(`label[for=${control.attributes("id")}]`).text());
      const free = wrapper.findAll("input[type=text]:not([aria-required]), select:not([aria-required])");
      expect(required.every((label) => /\(Pflichtfeld\)$/.test(label)), required.join()).toBe(true);
      expect(free.every((control) => !/\(Pflichtfeld\)/.test(wrapper.get(`label[for=${control.attributes("id")}]`).text()))).toBe(true);
      expect(required.length).toBe(wrapper.findComponent(RuleNew).exists() ? 3 : 2);
      wrapper.unmount();
    }
  });

  it("of an assessment is its parent and its kind; its name, duration, weight, grading and targets are free", () => {
    const wrapper = mount(AssessmentForm, { props: { documentId: "d1", read: assessmentsOf() } });
    const words = messages.documents.page.assessments.fields;
    const control = (label: string) => {
      const found = wrapper.findAll("label").find((one) => one.text() === label);
      if (!found) throw new Error(label);
      return wrapper.get(`#${found.attributes("for")}`);
    };

    for (const key of ["parent_id", "assessment_kind"] as const) {
      expect(control(words[key]).attributes("aria-required"), key).toBe("true");
      expect(words[key]).toMatch(/\(Pflichtfeld\)$/);
    }
    for (const key of ["label", "duration_minutes", "weight_percent", "graded"] as const) {
      expect(control(words[key]).attributes("aria-required"), key).toBeUndefined();
      expect(words[key]).not.toMatch(/\(|freiwillig/);
    }
    wrapper.unmount();
  });

  it("of an applicability context is none: every field of the context's form is free", () => {
    for (const field of form_().context.fields) {
      const wrapper = mount(FormFieldInput, {
        props: { field, values: field.values ?? [], modelValue: "", labels: messages.documents.tree.values.fields },
      });
      expect(wrapper.get("input, select").attributes("aria-required"), field.key).toBeUndefined();
      expect(wrapper.get("label").text(), field.key).not.toMatch(/\(|freiwillig/);
      wrapper.unmount();
    }
  });

  it("of a value's form is said to be required, one the form leaves free is not, a yes or no never", () => {
    const fields = form_().values.workloads.fields;
    for (const [key, expected] of [
      ["amount", "true"],
      ["unit", "true"],
      ["amount_to", undefined],
      ["workload_kind", undefined],
    ] as const) {
      const field = fields.find((one) => one.key === key);
      if (!field) throw new Error(key);
      const wrapper = mount(FormFieldInput, {
        props: { field, values: field.values ?? [], modelValue: "", labels: messages.documents.tree.values.fields },
      });
      expect(wrapper.get("input, select").attributes("aria-required"), key).toBe(expected);
      expect(wrapper.get("label").text().endsWith("(Pflichtfeld)"), key).toBe(expected === "true");
      wrapper.unmount();
    }
    const flag = fields.find((one) => one.key === "total");
    if (!flag) throw new Error("total");
    const box = mount(FormFieldInput, { props: { field: flag, values: [], modelValue: false, labels: messages.documents.tree.values.fields } });
    expect(box.get("input[type=checkbox]").attributes("aria-required")).toBeUndefined();
    box.unmount();
  });

  it("of a node's placement is its obligation; where it is, at which node and its weight are free", () => {
    const entry = { key: "placement-1", id: null, specification_id: "", variant_id: "", in_node_id: "", obligation: "", grade_weight: "" };
    const wrapper = mount(PlacementItemForm, {
      props: { entry, place: 0, sid: "s", specifications: [], variants: [], places: [], obligations: [], faults: {} },
    });
    const words = messages.documents.tree.placements.fields;
    const control = (label: string) => {
      const found = wrapper.findAll("label").find((one) => one.text() === label);
      if (!found) throw new Error(label);
      return wrapper.get(`#${found.attributes("for")}`);
    };

    expect(control(words.obligation).attributes("aria-required")).toBe("true");
    expect(words.obligation).toMatch(/\(Pflichtfeld\)$/);
    // one of the two places at least: neither alone is required, as the server says at the first
    for (const key of ["specification_id", "variant_id", "grade_weight"] as const) {
      expect(control(words[key]).attributes("aria-required"), key).toBeUndefined();
      expect(words[key]).not.toMatch(/\(|freiwillig/);
    }
    // where it is, chosen by a search in a group named for it
    const place = wrapper.findAll("fieldset").find((one) => one.get("legend").text() === words.in_node_id);
    if (!place) throw new Error(words.in_node_id);
    expect(place.get("input[type=search]").attributes("aria-required")).toBeUndefined();
    expect(words.in_node_id).not.toMatch(/\(|freiwillig/);
    wrapper.unmount();
  });
});

