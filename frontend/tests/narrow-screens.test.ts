import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { SRC, cssRules, stylesOf } from "./sources";

/**
 * At 320 px the findings and the register needed sideways scrolling to read a sentence, and a deep tree row kept
 * a third of its width (UI review m7, m8). jsdom lays nothing out: the rules are read from the components' styles.
 */
const source = (path: string) => readFileSync(join(SRC, ...path.split("/")), "utf8");

/** Where a table is stacked: at 40rem, that of the curricula, one column wider, at 50rem already (second look, N3). */
const widthOf = (file: string) => (/CurriculumTable|CoverageTable/.test(file) ? "50rem" : "40rem");

/** The body of the rule for `selector` where the file's table is stacked. */
function narrowRule(file: string, selector: string): string | undefined {
  const narrow = new RegExp(`@media \\(max-width: ${widthOf(file)}\\) \\{([\\s\\S]*?)\\n\\}`).exec(stylesOf(source(file)))?.[1] ?? "";
  return cssRules(narrow).find(({ selectors }) => selectors.includes(selector))?.body;
}

describe("a table of prose on a narrow screen", () => {
  it.each([
    ["components/DocumentFindings.vue", ".findings"],
    ["components/SourceTable.vue", ".register__table"],
    ["components/BatchSources.vue", ".batch-sources__table"],
    ["components/CurriculumTable.vue", ".curricula__table"],
  ])("stacks each row as a block: %s", (file, table) => {
    expect(narrowRule(file, `${table} tr`)).toMatch(/display:\s*block/);
    expect(narrowRule(file, `${table} td`)).toMatch(/display:\s*block/);
    // what a cell is, said before it, as its column's head no longer stands above it
    expect(narrowRule(file, `${table} td[data-label]::before`)).toMatch(/content:\s*attr\(data-label\)/);
  });

  // display: none took the column heads out of the accessibility tree, and display: block drops a table's roles in
  // some engines (UI review 1, finding 7)
  it.each([
    ["components/DocumentFindings.vue", ".findings"],
    ["components/SourceTable.vue", ".register__table"],
    ["components/BatchSources.vue", ".batch-sources__table"],
    ["components/CurriculumTable.vue", ".curricula__table"],
  ])("keeps its column heads and its table's roles: %s", (file, table) => {
    // its heads clipped below 40rem by the shared rule, not taken out by display: none
    expect(narrowRule(file, `${table} thead`) ?? "").not.toMatch(/display:\s*none/);
    expect(source(file)).toContain(`<thead role="rowgroup" class="visually-hidden-${widthOf(file) === "50rem" ? "medium" : "narrow"}">`);
    const roles: Record<string, string> = { table: "table", thead: "rowgroup", tbody: "rowgroup", tr: "row", th: "columnheader", td: "cell" };
    const tags = [...source(file).matchAll(/<(table|thead|tbody|tr|th|td)(?![\w-])((?:[^>"']|"[^"]*"|'[^']*')*)>/g)];
    expect(tags.length).toBeGreaterThan(6);
    for (const [, tag, attributes] of tags) expect(attributes, `<${tag}>`).toContain(`role="${roles[tag]}"`);
  });

  it("lists the countries with something to tell for each subject, and speaks of the others together: the holdings", () => {
    const file = "components/CoverageTable.vue";
    expect(narrowRule(file, ".coverage tr")).toMatch(/display:\s*block/);
    expect(narrowRule(file, ".coverage td")).toMatch(/display:\s*block/);
    expect(narrowRule(file, ".coverage td[data-label]::before")).toMatch(/content:\s*attr\(data-label\)/);
    expect(narrowRule(file, ".coverage td.coverage__nothing")).toMatch(/display:\s*none/);
    expect(narrowRule(file, ".coverage__rest")).toMatch(/display:\s*block/);
    // wide, the head and the subjects stay: a cell the keyboard comes to is not under them (WCAG 2.4.11)
    expect(cssRules(stylesOf(source(file))).find(({ selectors }) => selectors.includes(".coverage__scroll"))?.body).toMatch(/scroll-padding:/);
    // display: block drops a table's roles in some engines, and the subject heads its row
    for (const role of ["table", "rowgroup", "row", "columnheader", "rowheader", "cell"]) expect(source(file)).toContain(`role="${role}"`);
    expect(source(file)).toContain('class="visually-hidden-medium"');
  });

  it.each([
    ["components/DocumentFindings.vue", 2],
    ["components/SourceTable.vue", 4],
    ["components/BatchSources.vue", 2],
    ["components/CurriculumTable.vue", 4],
  ])("names the cells a stacked row labels by their column: %s", (file, count) => {
    expect(source(file).match(/:data-label="t\(/g)).toHaveLength(count);
  });
});

describe("the column heads of a stacked table", () => {
  it.each([
    ["40rem", "narrow"],
    ["50rem", "medium"],
  ])("are clipped below %s as visually-hidden clips, by one rule beside it", (width, name) => {
    const stylesheet = source("style.css");
    const hidden = cssRules(stylesheet).find(({ selectors }) => selectors.includes(".visually-hidden"))?.body;
    const narrow = new RegExp(`@media \\(max-width: ${width}\\) \\{\\s*\\.visually-hidden-${name} \\{([^}]*)\\}`).exec(stylesheet)?.[1];
    expect(hidden).toBeDefined();
    expect(narrow?.replace(/\s+/g, " ").trim()).toBe(hidden?.replace(/\s+/g, " ").trim());
  });
});

describe("words that do not fit", () => {
  // seen in a browser: "Niedersachse/n" at 800 px, headings cut without a hyphen at 320 px
  it("are hyphenated in headings, and widen the table of curricula before they are cut by a letter", () => {
    const headings = cssRules(source("style.css")).filter(({ selectors }) => selectors.includes("h1")).map((rule) => rule.body).join(" ");
    expect(headings).toMatch(/hyphens:\s*auto/);
    expect(headings).toMatch(/overflow-wrap:\s*break-word/);
    const table = cssRules(stylesOf(source("components/CurriculumTable.vue")));
    const cell = table.filter(({ selectors }) => selectors.includes(".curricula__table td")).map((rule) => rule.body).join(" ");
    expect(cell).toMatch(/overflow-wrap:\s*break-word/);
    expect(cell).not.toMatch(/anywhere/);
  });
});

describe("a batch's long titles on a narrow screen", () => {
  it.each([
    ["components/BatchSources.vue", ".batch-sources__title"],
    ["views/BatchView.vue", ".batch h1"],
    ["views/BatchesView.vue", ".batches__title"],
    ["components/BatchStart.vue", ".batch-start__failure ul"],
  ])("break anywhere: %s", (file, selector) => {
    const body = cssRules(stylesOf(source(file))).filter(({ selectors }) => selectors.includes(selector)).map((rule) => rule.body).join(" ");
    expect(body).toMatch(/overflow-wrap:\s*anywhere/);
  });
});

// seen in a browser: one long word in a row's title widened the page to 557 px at 320
describe("a curriculum of the editors' list on a narrow screen", () => {
  it.each([
    ["components/SettlingRow.vue", ".settling-row h4 a"],
    ["components/SettlingResults.vue", ".settling-results"],
    ["components/SettlingFreeze.vue", ".asked"],
    ["components/SettlingTwice.vue", ".twice"],
    ["components/SettlingRunning.vue", ".settling-running"],
  ])("breaks its title anywhere: %s", (file, selector) => {
    const body = cssRules(stylesOf(source(file))).filter(({ selectors }) => selectors.includes(selector)).map((rule) => rule.body).join(" ");
    expect(body).toMatch(/overflow-wrap:\s*anywhere/);
  });
});

describe("a document's occupation on a narrow screen", () => {
  it("lets names break anywhere, and its buttons wrap one under another", () => {
    const rules = cssRules(stylesOf(source("components/SpecificationOccupations.vue")));
    const body = (selector: string) => rules.filter(({ selectors }) => selectors.includes(selector)).map((rule) => rule.body).join(" ");
    expect(body(".trained p")).toMatch(/overflow-wrap:\s*anywhere/);
    expect(body(".trained__actions")).toMatch(/flex-wrap:\s*wrap/);
    expect(body(".trained__names .btn")).toMatch(/white-space:\s*normal/);
    expect(body(".trained__names .btn")).toMatch(/max-inline-size:\s*100%/);
    // the line that says what was done holds a name too: seen in a browser to widen the page
    const section = cssRules(stylesOf(source("components/DocumentOccupation.vue")));
    expect(section.find(({ selectors }) => selectors.includes(".occupation p"))?.body).toMatch(/overflow-wrap:\s*anywhere/);
  });
});

// a long word of the title pushed the page sideways at 320 px (browser trial, I3)
describe("a curriculum's name on a narrow screen", () => {
  it.each([
    ["views/DocumentView.vue", ".document__title"],
    ["views/DocumentTreeView.vue", ".document-tree__title"],
  ])("breaks anywhere rather than widen the page: %s", (file, selector) => {
    expect(source(file)).toContain(`<bdi class="${selector.slice(1)}">`);
    expect(cssRules(stylesOf(source(file))).find(({ selectors }) => selectors.includes(selector))?.body).toMatch(/overflow-wrap:\s*anywhere/);
  });
});

describe("a deep tree row on a narrow screen", () => {
  // Levels 4 to 7 shared one indent at 320 px (browser check 2, defect 3): every level is told apart by a step of
  // at least 6 px, and a level-7 row (depth 6) keeps 60 % of 320 px for its text. Measured at 320 px, the text
  // of a row without indent runs 233 px (x 55 to 288), so six steps may take at most 41 px.
  it("tells every level apart by its indent and keeps a level-7 row's text room", () => {
    const file = "components/TreeView.vue";
    expect(source(file)).toContain("'--tree-depth'");
    const step = /padding-inline-start:\s*calc\(var\(--tree-depth\) \* ([\d.]+)rem\)/.exec(narrowRule(file, ".tree__row") ?? "")?.[1];
    expect(step, "one step per level, in rem").toBeDefined();
    const px = Number(step) * 16;
    expect(px).toBeGreaterThanOrEqual(6);
    expect(233 - 6 * px).toBeGreaterThanOrEqual(0.6 * 320);
  });
});

describe("an entry of a row's values on a narrow screen", () => {
  // jsdom lays nothing out: below 40rem the entry's fields stand one under another, a select keeping the width to
  // show its value, and wide its columns collapse to the container rather than widen the page (SC 1.4.10)
  it("stacks its fields one under another, and caps its columns at its width", () => {
    const file = "components/ValueItemForm.vue";
    expect(narrowRule(file, ".value-item__fields")).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\)/);
    expect(stylesOf(source(file))).toMatch(/repeat\(auto-fill, minmax\(min\(12rem, 100%\), 1fr\)\)/);
  });

  it("stacks an applicability context's fields so too, and caps its columns at its width", () => {
    const file = "components/ContextItemForm.vue";
    expect(narrowRule(file, ".context-item__fields")).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\)/);
    expect(stylesOf(source(file))).toMatch(/repeat\(auto-fill, minmax\(min\(12rem, 100%\), 1fr\)\)/);
  });

  it("lets a rule's wording, option texts and links break anywhere rather than widen the page", () => {
    expect(cssRules(stylesOf(source("components/DocumentRules.vue"))).find(({ selectors }) => selectors.includes(".rules__text"))?.body).toMatch(
      /overflow-wrap:\s*anywhere/,
    );
  });

  it("lets an assessment's name, what it assesses and its form's lists keep to the page's width", () => {
    const item = cssRules(stylesOf(source("components/AssessmentItem.vue")));
    const form = cssRules(stylesOf(source("components/AssessmentForm.vue")));
    expect(item.find(({ selectors }) => selectors.includes(".assessment__title bdi"))?.body).toMatch(/overflow-wrap:\s*anywhere/);
    const targets = cssRules(stylesOf(source("components/RuleTargets.vue")));
    expect(targets.find(({ selectors }) => selectors.includes(".rule-targets__list label"))?.body).toMatch(/overflow-wrap:\s*anywhere/);
    expect(form.find(({ selectors }) => selectors.includes(".assessment-form select"))?.body).toMatch(/max-inline-size:\s*100%/);
  });

  it("stacks a placement's fields, keeps its lists to the page's width and lets its words break anywhere", () => {
    const file = "components/PlacementItemForm.vue";
    expect(narrowRule(file, ".placement-item__fields")).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\)/);
    const item = cssRules(stylesOf(source(file)));
    expect(item.find(({ selectors }) => selectors.includes(".placement-item select"))?.body).toMatch(/max-inline-size:\s*100%/);
    const section = cssRules(stylesOf(source("components/PlacementList.vue")));
    expect(section.find(({ selectors }) => selectors.includes(".node-placements__list li"))?.body).toMatch(/overflow-wrap:\s*anywhere/);
  });

  it("keeps a placement's place search and its paths to the page's width, a long path breaking anywhere", () => {
    const rules = cssRules(stylesOf(source("components/PlacePicker.vue")));
    const of = (selector: string) => rules.filter(({ selectors }) => selectors.includes(selector)).map(({ body }) => body).join(";");
    expect(of(".place-picker")).toMatch(/min-inline-size:\s*0/);
    expect(of(".place-picker__place")).toMatch(/overflow-wrap:\s*anywhere/);
    expect(of(".place-picker__place")).toMatch(/max-inline-size:\s*100%/);
    expect(of(".place-picker__chosen bdi")).toMatch(/overflow-wrap:\s*anywhere/);
  });

  it("keeps a workload's periods within its width, their fields stacked as every entry's", () => {
    const file = "components/ValueItemForm.vue";
    const periods = cssRules(stylesOf(source(file))).find(({ selectors }) => selectors.includes(".value-item__periods"));
    expect(periods?.body).toMatch(/min-inline-size:\s*0/);
    // a period is an entry of the same form: its fields stack under the same rule
    expect(narrowRule(file, ".value-item__fields")).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\)/);
  });

  it("keeps the review of concepts to the page's width, a long word breaking anywhere", () => {
    const of = (file: string, selector: string) =>
      cssRules(stylesOf(source(file)))
        .filter(({ selectors }) => selectors.includes(selector))
        .map(({ body }) => body)
        .join(";");
    expect(of("views/ConceptReviewView.vue", ".concept-review__list")).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\)/);
    for (const [file, block, prose] of [
      ["components/ConceptGroupItem.vue", ".proposal", ".proposal p"],
      ["components/ConceptPassages.vue", ".passages", ".passages__documents"],
      ["components/ConceptEditor.vue", ".concept-editor", ".concept-editor p"],
      ["components/ConceptMergeForm.vue", ".concept-merge", ".concept-merge p"],
      ["components/ConceptExisting.vue", ".concept-existing", ".concept-existing p"],
      ["components/ConceptDecisions.vue", ".decisions", ".decisions__list"],
    ]) {
      expect(of(file, block), file).toMatch(/min-inline-size:\s*0/);
      expect(of(file, prose), file).toMatch(/overflow-wrap:\s*anywhere/);
    }
    expect(of("components/ConceptGroupFacts.vue", ".proposal-facts__heading")).toMatch(/overflow-wrap:\s*anywhere/);
  });

  // a long word of a title widened its link's box, and the page with it (seen at 320 px, plan M4 A5)
  it("keeps what a search found to the page's width, a long word breaking anywhere", () => {
    const rules = cssRules(stylesOf(source("components/HitList.vue")));
    const of = (selector: string) => rules.filter(({ selectors }) => selectors.includes(selector)).map(({ body }) => body).join(";");
    for (const list of [".hits", ".hits__sections"]) expect(of(list), list).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\)/);
    for (const text of [".hits__item", ".hits__title"]) expect(of(text), text).toMatch(/overflow-wrap:\s*anywhere/);
    expect(of(".hits__facts")).toMatch(/flex-wrap:\s*wrap/);
  });

  it("keeps the review of alignments to the page's width, a long word breaking anywhere", () => {
    const of = (file: string, selector: string) =>
      cssRules(stylesOf(source(file)))
        .filter(({ selectors }) => selectors.includes(selector))
        .map(({ body }) => body)
        .join(";");
    expect(of("views/AlignmentReviewView.vue", ".alignment-review__list")).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\)/);
    for (const [file, block, prose] of [
      ["components/AlignmentRun.vue", ".alignment-run", ".alignment-run p"],
      ["components/AlignmentFilter.vue", ".alignment-filter", ".alignment-filter"],
      ["components/AlignmentItem.vue", ".alignment-item", ".alignment-item"],
      ["components/AlignmentEntry.vue", ".alignment-entry", ".alignment-entry p"],
      ["components/AlignmentDecisions.vue", ".alignment-decisions", ".alignment-decisions ol"],
      ["components/ArticleIntroduction.vue", ".article-introduction", ".article-introduction"],
      ["components/PickerIntroductions.vue", ".picker-introductions", ".picker-introductions"],
    ]) {
      expect(of(file, block), file).toMatch(/min-inline-size:\s*0/);
      expect(of(file, prose), file).toMatch(/overflow-wrap:\s*anywhere/);
    }
    for (const file of ["AlignmentItem.vue", "AlignmentChoice.vue"].map((name) => `components/${name}`)) {
      expect(stylesOf(source(file)), file).toMatch(/__actions \{\s*display: flex;\s*flex-wrap: wrap/);
    }
    expect(of("components/AlignmentRelation.vue", ".alignment-relation select")).toMatch(/max-inline-size:\s*100%/);
    expect(of("components/AlignmentFilter.vue", ".alignment-filter select")).toMatch(/max-inline-size:\s*100%/);
    // the line at the viewport's end covers nothing the keyboard goes to
    expect(stylesOf(source("views/AlignmentReviewView.vue"))).toMatch(/scroll-margin-block-end:\s*calc\(var\(--said-height/);
  });

  it("keeps a concept's page to its width, a long name breaking anywhere", () => {
    for (const [file, block] of [
      ["views/ConceptView.vue", ".concept"],
      ["components/ConceptAlignments.vue", ".concept-alignments"],
      ["components/ConceptAlignmentEditor.vue", ".concept-alignment-editor"],
    ]) {
      const rule = cssRules(stylesOf(source(file))).find(({ selectors }) => selectors.includes(block))?.body;
      expect(rule, file).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\)/);
      expect(rule, file).toMatch(/overflow-wrap:\s*anywhere/);
    }
    expect(stylesOf(source("components/ConceptAlignmentEditor.vue"))).toMatch(/scroll-margin-block-end:\s*calc\(var\(--said-height/);
  });

  it("lets a value's words and a level's label break anywhere rather than widen the panel", () => {
    expect(cssRules(stylesOf(source("components/ValueList.vue"))).find(({ selectors }) => selectors.includes(".value-list__words"))?.body).toMatch(
      /overflow-wrap:\s*anywhere/,
    );
  });
});

