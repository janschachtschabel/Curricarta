// A published curriculum's tree as an account reads it that may not edit it (plan M4v A5): what it is told, what it is
// told in place of what is withheld, and that the page asks for nothing it would be refused.
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterView } from "vue-router";

import * as api from "@/api";
import { ApiError, type CurriculumDocument, type TreeAnchor } from "@/api";
import InterpretationNext from "@/components/InterpretationNext.vue";
import { t } from "@/i18n/de";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";

import { violations } from "./axe";
import { block } from "./conversions";
import { documentOf } from "./documentFixtures";
import { conceptOf, decompositionOf, linkOf } from "./interpretationFixtures";
import { CV, form_, node_, statement_, tree_ } from "./treeFixtures";

const ORIGINAL = "https://example.org/lehrplan.pdf";
const WITHHELD = "Wortlaut hier nicht gezeigt";
let shown: VueWrapper | null = null;
let asked: string[] = [];

function anchor(): TreeAnchor {
  return { id: "q1", page_start: 5, page_end: 5, printed_page: null, quote: null, match_kind: CV + "match_exact", match_score: 1, blocks: ["p5-b2"] };
}

/** The tree as the server tells it to a reader; without its wording unless `wording` is full. */
function told(wording: api.Wording): api.Tree {
  const verbatim = wording === "full" ? "Sie messen." : null;
  const nodes = [
    node_("a", {
      fields: { original_title: "Optik", code: "LF 1", function: CV + "fn_area" },
      findings: null,
      statements: [
        statement_("s1", { fields: { verbatim, statement_kind: CV + "kind_learningOutcome", addressees: [CV + "addr_learner"] }, text_hash: null, anchors: [anchor()] }),
      ],
    }),
  ];
  return tree_(nodes, { editable: false, reviewable: false, closed: "frozen", counts: null, wording });
}

/** Opens the tree as a reader, each request it sends noted by its path. */
async function open(wording: api.Wording, { query = {}, changes = {} }: { query?: Record<string, string>; changes?: Partial<CurriculumDocument> } = {}) {
  vi.spyOn(api, "getDocument").mockResolvedValue(
    documentOf({
      own: false,
      may_edit: false,
      wording,
      origin_url: ORIGINAL,
      frozen_at: "2026-11-03T10:00:00Z",
      published_at: "2026-11-04T10:00:00Z",
      ...changes,
    }),
  );
  vi.spyOn(api, "getTree").mockResolvedValue(told(wording));
  await router.push({ name: "documentTree", params: { id: "d1" }, query });
  shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

beforeEach(() => {
  vi.restoreAllMocks();
  asked = [];
  api.setToken("curricarta_token");
  setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string) => {
      asked.push(address);
      return Promise.resolve(new Response(JSON.stringify({ code: "not_yours_to_edit", detail: "" }), { status: 403 }));
    }),
  );
  vi.spyOn(api, "getForm").mockResolvedValue(form_());
  vi.spyOn(api, "getDocumentBlocks").mockResolvedValue({
    page: 1,
    pages: 9,
    printed_page: null,
    blocks: [block("p1-b1", "Erster")],
    continued: [],
  });
  vi.spyOn(api, "getStatementInterpretation").mockResolvedValue({ statement_id: "s1", decompositions: [], links: [], labels: {} });
  vi.spyOn(api, "getNodeInterpretation").mockResolvedValue({ node_id: "a", links: [] });
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  clearSession();
  api.clearToken();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

describe("a published curriculum's tree, for who only reads it", () => {
  it.each([
    // without the wording there is no source to find it by
    ["row", "hidden", { zeile: "node:a" }, "statement:s1", undefined],
    ["page of the source", "full", {}, undefined, "4"],
  ] as const)("says that the curriculum is gone, and the way on, where the next %s finds it withdrawn", async (_what, wording, query, zeile, seite) => {
    const wrapper = await open(wording, { query });
    const away = new ApiError("server", 404, "no_document");
    for (const name of ["getDocument", "getTree", "getStatementInterpretation", "getDocumentBlocks"] as const) {
      vi.spyOn(api, name).mockRejectedValue(away);
    }

    await router.push({ query: { ...query, ...(zeile && { zeile }), ...(seite && { seite }) } });
    await flushPromises();

    expect(wrapper.text()).toContain(t("documents.page.notFoundTitle"));
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    // the document is missing too: no way back to it
    const ways = wrapper.findAll("a").map((one) => one.attributes("href"));
    expect(ways).toContain("/dokumente");
    expect(ways).not.toContain("/dokumente/d1");
    expect(wrapper.get("h1").text()).toBe("Lehrplan"); // no word of the app
    // heard, named by the tab, and the keyboard at it (browser trial, M1)
    expect(wrapper.get("[data-test=tree-status]").text()).toBe(t("documents.page.notFoundTitle"));
    expect(document.title).toContain(t("documents.page.notFoundTitle"));
    expect(document.activeElement?.textContent).toContain(t("documents.page.notFoundTitle"));
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("shows the outline and says the wording is not released", async () => {
    const wrapper = await open("hidden", { query: { zeile: "statement:s1" } });

    const rows = wrapper.findAll("[role=treeitem]").map((row) => row.text());
    expect(rows[0]).toContain("Optik");
    expect(rows[1]).toContain(WITHHELD);
    // the outline of a curriculum, in no word of the app
    expect(wrapper.get("h1").text()).toBe("Lesen: Lehrplan Physik");
    expect(wrapper.get("#document-tree-rows").text()).toBe("Gliederung und Aussagen");
    expect(rows[1]).toContain("Noch nicht geprüft");
    expect(wrapper.text()).not.toContain("Bearbeiten dürfen");
    // explained once, at the top, with the way to the original
    expect(wrapper.findAll("[data-test=withheld]")).toHaveLength(1);
    const original = wrapper.get("[data-test=withheld] a");
    expect(original.text()).toContain("Zum Original");
    expect([original.attributes("href"), original.attributes("rel"), original.attributes("target")]).toEqual([ORIGINAL, "noopener noreferrer", "_blank"]);
    // the wording's own field says it is withheld, not that it is missing
    const panel = wrapper.get(".row-panel");
    expect(panel.text()).toContain(WITHHELD);
    expect(panel.get(".row-detail__fields").text()).not.toContain(t("documents.tree.notGiven"));
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("gives no way to an original that has no public address", async () => {
    const wrapper = await open("quote", { changes: { origin_url: null } });

    expect(wrapper.get("[data-test=withheld]").text()).toContain("Wortlaut");
    expect(wrapper.find("[data-test=withheld] a").exists()).toBe(false);
  });

  it("leaves the source view out where its blocks are not told", async () => {
    const wrapper = await open("hidden", { query: { zeile: "statement:s1" } });

    expect(api.getDocumentBlocks).not.toHaveBeenCalled();
    expect(wrapper.find(".source").exists()).toBe(false);
    for (const gone of [t("documents.tree.jump.toSource"), t("documents.tree.anchors.show", { page: 5 }), "p5-b2"]) {
      expect(wrapper.text()).not.toContain(gone);
    }
  });

  it.each(["file_hidden", "wording_hidden"])("takes the source view away without a word where its blocks are refused: %s", async (code) => {
    vi.mocked(api.getDocumentBlocks).mockRejectedValue(new ApiError("forbidden", 403, code));
    const wrapper = await open("full", { query: { zeile: "statement:s1" } });

    expect(wrapper.text()).toContain("Sie messen.");
    expect(wrapper.find(".source").exists()).toBe(false);
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(wrapper.text()).not.toContain(t("conversionPage.hiddenTitle"));
    expect(wrapper.get("[data-test=tree-status]").text()).toBe(""); // it was never there to be missed
    expect(wrapper.text()).not.toContain(t("documents.tree.jump.toSource"));
  });

  // the source went without a word, the rows kept their wording until the page was loaded again (browser trial, M2)
  it("says that the source is closed where it was shown before, reads the tree again and keeps the keyboard near", async () => {
    const wrapper = await open("full", { query: { zeile: "statement:s1" } });
    vi.mocked(api.getDocumentBlocks).mockRejectedValue(new ApiError("forbidden", 403, "file_hidden"));
    vi.mocked(api.getTree).mockResolvedValue(told("hidden"));
    vi.mocked(api.getDocument).mockResolvedValue(documentOf({ own: false, may_edit: false, wording: "hidden", origin_url: ORIGINAL, frozen_at: "2026-11-03T10:00:00Z", published_at: "2026-11-04T10:00:00Z" }));

    const next = wrapper.findAll(".source button").find((one) => one.text() === t("conversionPage.pager.next"));
    (next?.element as HTMLElement).focus();
    await next?.trigger("click");
    await flushPromises();

    expect(wrapper.find(".source").exists()).toBe(false);
    expect(wrapper.get("[data-test=tree-status]").text()).toBe("Die Quelle zeigen wir hier nicht mehr.");
    expect(wrapper.get(".document-tree__side [data-test=source-closed]").text()).toBe("Die Quelle zeigen wir hier nicht mehr."); // seen, where it was
    expect(wrapper.text()).not.toContain("Sie messen.");
    expect(wrapper.find("[data-test=withheld]").exists()).toBe(true);
    expect(document.activeElement).toBe(wrapper.get(".row-panel h2").element);
  });

  it("promises a place in the source only where there is one", async () => {
    const without = await open("hidden");
    expect(without.get(".row-panel").text()).toContain("Hier stehen dann ihre Felder und Fundstellen.");
    without.unmount();
    expect((await open("full")).get(".row-panel").text()).toContain("darunter ihre Stelle in der Quelle.");
  });

  it("puts no quotation marks around wording it does not show", async () => {
    expect((await open("hidden", { query: { zeile: "statement:s1" } })).get("[data-test=row-interpretation-row]").text()).toBe(WITHHELD);
    shown?.unmount();
    expect((await open("full", { query: { zeile: "statement:s1" } })).get("[data-test=row-interpretation-row]").text()).toMatch(/^„.*Sie messen\..*“$/);
  });

  it("shows the wording and the source where both are told", async () => {
    const wrapper = await open("full", { query: { zeile: "statement:s1" } });

    expect(wrapper.find("[data-test=withheld]").exists()).toBe(false);
    expect(wrapper.find(".source").exists()).toBe(true);
    expect(wrapper.text()).toContain(t("documents.tree.jump.toSource"));
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it.each([{}, { zeile: "node:a" }, { zeile: "statement:s1" }])("asks for nothing it is refused, and offers nothing to change: %o", async (query) => {
    const wrapper = await open("full", { query: query as Record<string, string> });

    expect(asked).toEqual([]); // whatever is not answered above
    expect(wrapper.find(".tree-tools button").exists()).toBe(false);
    expect(wrapper.find(".review-toggles").exists()).toBe(false);
    expect(wrapper.findComponent(InterpretationNext).exists()).toBe(false); // what is left to review is not told them
    expect(wrapper.text()).not.toContain(t("documents.tree.filter.all")); // the counts by status are the editors'
    expect(wrapper.text()).not.toContain(t("interpretation.row.beside"));
    expect(wrapper.text()).not.toContain(t("documents.tree.closed.frozen")); // no draft copy is theirs to make
  });

  it("reads what is confirmed of the interpretation, to look at alone", async () => {
    const link = linkOf("l1", conceptOf("k1", "Lichtbrechung"));
    vi.spyOn(api, "getStatementInterpretation").mockResolvedValue({
      statement_id: "s1",
      decompositions: [decompositionOf("z1", { action_text: null, object_text: null, links: [link], checks: ["object_not_verbatim"] })],
      links: [],
      labels: {},
    });
    const wrapper = await open("hidden", { query: { zeile: "statement:s1" } });

    const section = wrapper.get(".row-interpretation");
    expect(section.text()).toContain("Lichtbrechung");
    // what the back check found is a hint to who works on it
    expect(section.text()).not.toContain(t("interpretation.decomposition.notes"));
    expect(section.get("dl").text()).toContain(WITHHELD);
    expect(section.findAll("button")).toHaveLength(0);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("says that nothing is confirmed of a row, not that nothing was read", async () => {
    const wrapper = await open("full", { query: { zeile: "statement:s1" } });

    const section = wrapper.get(".row-interpretation");
    expect(section.text()).toContain(t("interpretation.row.noneConfirmed"));
    expect(section.findAll("button")).toHaveLength(0); // no concept to add
  });
});
