import { mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";

import type { Form } from "@/api";
import ValueSection from "@/components/ValueSection.vue";
import { rowsOf, type Row } from "@/documentTree";
import { t } from "@/i18n/de";
import { assessmentRow, specificationRow, type HolderRow } from "@/valueHolder";

import { ASSESSMENT_FORM, assessmentOf } from "./assessmentFixtures";
import { violations } from "./axe";
import { SCOPE_FORM, valuedSpecification } from "./scopeFixtures";
import { form_, node_, statement_ } from "./treeFixtures";

// The buttons that add a value name what they add to, after their visible words (WCAG 2.5.3): a page shows many value
// sections, and a screen reader's list of buttons them all (plan M3a L).
let shown: VueWrapper | null = null;

afterEach(() => {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
});

function adds(row: HolderRow, form: Form): (string | undefined)[] {
  shown?.unmount();
  shown = mount(ValueSection, {
    props: { row, form, documentId: "d1", editable: true, reviewable: false, closedBy: null },
    attachTo: document.body,
  });
  return shown.findAll(".value-section__add").map((add) => {
    const name = add.attributes("aria-label");
    expect(name?.startsWith(add.text())).toBe(true);
    return name;
  });
}

describe("a value section's add buttons", () => {
  it("name the specification, and within it the context or the workload they add to", async () => {
    const specification = valuedSpecification();
    const names = adds(specificationRow(specification), SCOPE_FORM);

    for (const name of [
      `Niveau hinzufügen: ${specification.title}`,
      `Zeitraum hinzufügen: Umfang 1, ${specification.title}`,
      `Niveau hinzufügen: Geltungskontext 1, ${specification.title}`,
      `Geltungskontext hinzufügen: ${specification.title}`,
    ]) {
      expect(names).toContain(name);
    }
    expect(new Set(names).size).toBe(names.length);
    expect(await violations((shown as VueWrapper).html())).toEqual([]);
  });

  it("name an assessment, a node by its code and title, a statement by the start of its wording", () => {
    const wording = "Die Lernenden messen. ".repeat(10).trim();
    const statement = statement_("s1", { fields: { verbatim: wording } });
    const rows = rowsOf([node_("a", { fields: { original_title: "Optik", code: "LF 1" }, statements: [statement] }), node_("b", { fields: {} })]);

    expect(adds(assessmentRow(assessmentOf()), ASSESSMENT_FORM)).toEqual(["Niveau hinzufügen: Abschlussprüfung"]);
    expect(adds(rows.get("node:a") as Row, form_())).toContain("Umfang hinzufügen: LF 1 Optik");
    expect(adds(rows.get("node:b") as Row, form_())).toContain(`Umfang hinzufügen: ${t("documents.tree.untitled")}`);
    const [level] = adds(rows.get("statement:s1") as Row, form_());
    expect(level?.startsWith("Niveau hinzufügen: Die Lernenden messen.")).toBe(true);
    expect(level?.endsWith("…")).toBe(true);
    expect(level?.length).toBeLessThanOrEqual("Niveau hinzufügen: ".length + 80);
  });
});
