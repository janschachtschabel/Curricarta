import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { defineComponent, h } from "vue";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import type { DocumentFinding } from "@/api";
import DocumentAssessments from "@/components/DocumentAssessments.vue";
import DocumentFindings from "@/components/DocumentFindings.vue";
import DocumentRules from "@/components/DocumentRules.vue";
import DocumentScope from "@/components/DocumentScope.vue";
import { findingEntry, focusText } from "@/findingWords";
import { t } from "@/i18n/de";
import { router } from "@/router";

import { ASSESSMENT_FORM, assessmentsOf, examWithPart } from "./assessmentFixtures";
import { violations } from "./axe";
import { ruleOf, rulesOf } from "./ruleFixtures";
import { specificationsOf } from "./scopeFixtures";

// A finding on an entry of the document's page leads to that entry, beside it on the page (plan M3a L).
let shown: VueWrapper | null = null;

function about(focus: Partial<DocumentFinding["focus"]>): DocumentFinding {
  return {
    rule: "shacl.SpecificationShape", severity: "violation", stage: "X6", path: null, message: "fehlt", message_lang: "de", unit: null,
    focus: { kind: "workload", id: "v1", label: "Physik", holder_kind: null, holder_id: null, placed_node_id: null, ...focus },
  };
}

/** The findings under the sections whose entries they are about, as on the document's page. */
async function page(findings: DocumentFinding[]): Promise<VueWrapper> {
  vi.spyOn(api, "getFindings").mockResolvedValue({ counts: { violation: findings.length, warning: 0, info: 0 }, findings, truncated: false, repairable: [] });
  const Page = defineComponent({
    render: () => [
      h(DocumentScope, { documentId: "d1", sector: "school" }),
      h(DocumentRules, { documentId: "d1" }),
      h(DocumentAssessments, { documentId: "d1", sector: "school" }),
      h(DocumentFindings, { documentId: "d1", own: false, busy: false, refresh: 0 }),
    ],
  });
  shown = mount(Page, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const link = (wrapper: VueWrapper, finding: DocumentFinding) => {
  const found = wrapper.findAll("tbody a").find((one) => one.text() === focusText(finding));
  if (!found) throw new Error(focusText(finding));
  return found;
};

beforeEach(() => {
  vi.restoreAllMocks();
  Element.prototype.scrollIntoView = vi.fn();
  vi.spyOn(api, "getSpecifications").mockResolvedValue(specificationsOf());
  vi.spyOn(api, "getRules").mockResolvedValue(rulesOf());
  vi.spyOn(api, "getAssessments").mockResolvedValue(assessmentsOf({ assessments: examWithPart() }));
  vi.spyOn(api, "getForm").mockResolvedValue(ASSESSMENT_FORM);
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
});

describe("a finding on an entry of the document's page", () => {
  it("leads the keyboard to the entry's heading, which names it", async () => {
    const specification = specificationsOf().specifications[0];
    const rule = ruleOf();
    const cases: [DocumentFinding, string][] = [
      [about({ holder_kind: "specification", holder_id: specification.id }), specification.title],
      [about({ kind: "frame_part", id: rule.id, label: rule.verbatim }), rule.verbatim ?? ""],
      [about({ kind: "assessment", id: "a1", label: "Abschlussprüfung" }), "Abschlussprüfung"],
      [about({ kind: "level_assignment", label: "Teil 1", holder_kind: "assessment", holder_id: "a2" }), "Teil 1"],
    ];
    const wrapper = await page(cases.map(([finding]) => finding));
    const at = router.currentRoute.value.fullPath;

    for (const [finding, name] of cases) {
      const to = link(wrapper, finding);
      expect(to.attributes("href")).toBe(`#${findingEntry(finding)?.id}`);
      await to.trigger("click");
      const entry = document.activeElement;
      expect(entry?.tagName).toBe("H3");
      expect(entry?.id).toBe(findingEntry(finding)?.id);
      expect(entry?.getAttribute("aria-label") ?? entry?.textContent).toContain(name);
    }
    // the router saw no move
    expect(router.currentRoute.value.fullPath).toBe(at);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("says a rule's status in its heading's name too, as it stands there to read", async () => {
    const wrapper = await page([]);

    const heading = wrapper.get("[data-test=rule] h3");
    expect(heading.attributes("aria-label")).toContain(heading.get(".status-badge").text());
  });

  it("leads to the section where the entry is not on the page", async () => {
    const finding = about({ kind: "assessment", id: "gone", label: "Alt" });
    const wrapper = await page([finding]);

    await link(wrapper, finding).trigger("click");
    expect(document.activeElement?.id).toBe("document-assessments");
    expect(document.activeElement?.textContent).toBe(t("documents.page.assessments.heading"));
  });
});
