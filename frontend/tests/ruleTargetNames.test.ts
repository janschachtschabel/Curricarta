import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import DocumentRules from "@/components/DocumentRules.vue";
import { t } from "@/i18n/de";

import { violations } from "./axe";
import { ruleOf, rulesOf } from "./ruleFixtures";

// A row a rule may name that has no words of its own - a node with neither code nor title - by the list's words for it.
const UNNAMED = t("documents.page.rules.unnamedRow");
const TARGETS: api.RuleTarget[] = [
  { id: "n1", kind: "node", label: "LF 1 Optik" },
  { id: "n0", kind: "node", label: null },
];
let shown: VueWrapper | null = null;

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "getRules").mockResolvedValue(rulesOf({ targets: TARGETS }));
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
});

const labels = (wrapper: VueWrapper, list: "offered" | "chosen") =>
  wrapper.get(".rule-targets").findAll(`[data-test=targets-${list}] label`).map((one) => one.text());

describe("a row without words a rule may name", () => {
  it("is listed, found by the search, chosen and let go, kept and sent, by the list's words", async () => {
    const edited = vi.spyOn(api, "editRule").mockResolvedValue(ruleOf({ revision: 2 }));
    const wrapper = (shown = mount(DocumentRules, { props: { documentId: "d1", refresh: 0 }, attachTo: document.body }));
    await flushPromises();
    await wrapper.get(".rules__edit").trigger("click");
    expect(labels(wrapper, "offered")).toEqual(["LF 1 Optik", UNNAMED]);

    await wrapper.get(".rule-targets input[type=search]").setValue(UNNAMED.slice(0, 4).toLowerCase());
    expect(labels(wrapper, "offered")).toEqual([UNNAMED]);
    const box = wrapper.get<HTMLInputElement>(".rule-targets [data-test=targets-offered] input");
    expect(box.element.labels?.[0]?.textContent?.trim()).toBe(UNNAMED);
    await box.setValue(true);
    await flushPromises();
    expect(labels(wrapper, "chosen")).toEqual([UNNAMED]);
    expect(wrapper.get(".rule-targets__status").text()).toBe(t("documents.page.rules.chosenSaid", { label: UNNAMED }));
    expect(await violations(wrapper.html())).toEqual([]);

    vi.mocked(api.getRules).mockResolvedValue(rulesOf({ targets: TARGETS, editable: false, closed: "job_open" }));
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();
    expect(wrapper.get(".closed-draft dd").text()).toBe(UNNAMED);

    vi.mocked(api.getRules).mockResolvedValue(rulesOf({ targets: TARGETS }));
    await wrapper.setProps({ refresh: 2 });
    await flushPromises();
    await wrapper.get("form.rule-form").trigger("submit");
    await flushPromises();
    expect(edited).toHaveBeenCalledWith("r1", 1, { applies_to: ["n0"] });
  });
});
