import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as api from "@/api";

import RowPanel from "@/components/RowPanel.vue";
import { rowsOf, type Row, type RowKey } from "@/documentTree";
import { t } from "@/i18n/de";

import { noInterpretation, readOf } from "./interpretationFixtures";
import { deferred } from "./registerEntries";
import { CV, field, form_, node_, noValues, statement_, tree_, value_ } from "./treeFixtures";

let shown: VueWrapper | null = null;

/** Where a concept's name leads. */
const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: "/konzepte/:id", name: "concept", component: { template: "<p></p>" } }],
});

beforeEach(() => {
  vi.restoreAllMocks();
  noInterpretation();
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
});

const NODES = [node_("a", { fields: { original_title: "Optik", code: "LF 1" } })];
const ROW = rowsOf(NODES).get("node:a") as Row;

describe("the panel of a row being added", () => {
  it("gives the form why the tree, read anew, closed under it", async () => {
    shown = mount(RowPanel, {
      props: {
        row: ROW,
        tree: tree_(NODES),
        form: form_(),
        documentId: "d1",
        creating: { kind: "node", document: "d1", parent: "a" },
      },
      attachTo: document.body,
    });
    await shown.get(".row-creator input").setValue("Neu");

    await shown.setProps({ tree: tree_(NODES, { editable: false, closed: "frozen" }) });

    expect(shown.get(".row-creator__closed [role=alert]").text()).toBe(t("refusals.frozen"));
    expect(shown.find(".row-creator form").exists()).toBe(false);
  });
});

describe("the values of the row chosen", () => {
  const WORKLOAD = {
    id: "w1",
    origin: CV + "orig_human",
    review_status: CV + "rev_proposed",
    revision: 1,
    amount: 80,
    amount_to: null,
    unit: CV + "unit_lesson",
    workload_kind: null,
    is_recommendation: false,
    minutes_per_unit: null,
    total: false,
    periods: [],
  };
  const VALUED = [node_("a", { fields: { original_title: "Optik", code: "LF 1" }, values: { ...noValues(), workloads: [WORKLOAD] } })];
  const VALUED_ROW = rowsOf(VALUED).get("node:a") as Row;

  function panel(tree = tree_(VALUED)): VueWrapper {
    shown = mount(RowPanel, { props: { row: VALUED_ROW, tree, form: form_(), documentId: "d1" }, attachTo: document.body });
    return shown;
  }

  it("stand in their form where the tree is open, a draft of them open to the leave guard as one of the fields", async () => {
    const wrapper = panel();

    expect(wrapper.get(".value-section h3").text()).toBe("Niveau, Zeit, Umfang");
    await wrapper.get(".value-section fieldset input").setValue("90");
    expect(wrapper.emitted("dirty")?.at(-1)).toEqual([true]);
    // the fields' editor has no draft: the values' still keeps the guard asking
    await wrapper.get(".row-editor input").setValue("Licht");
    await wrapper.get(".row-editor input").setValue("Optik");
    expect(wrapper.emitted("dirty")?.at(-1)).toEqual([true]);
  });

  it("have the tree read again once saved or reviewed: the holder's revision moved", async () => {
    vi.spyOn(api, "setNodeValues").mockResolvedValue({ ...VALUED[0], revision: 2 });
    vi.spyOn(api, "setReview").mockResolvedValue({ revisions: [{ id: "w1", revision: 2 }], nodes: [] });
    const wrapper = panel();
    await wrapper.get(".value-section fieldset input").setValue("90");
    await wrapper.get(".value-section form").trigger("submit");
    await flushPromises();
    expect(wrapper.emitted("changed")).toHaveLength(1);

    const toggles = wrapper.get(".value-section [role=group]");
    await toggles.findAll("button")[1]?.trigger("click");
    await flushPromises();

    expect(wrapper.emitted("changed")).toHaveLength(2);
    // the value's, told apart from the row's own: "Prüfstand: Bestätigt."
    expect(wrapper.get(".row-panel__status").text()).toBe("Prüfstand von „80 Unterrichtsstunden“: Bestätigt.");
  });

  it("read in words where the tree is closed", () => {
    const wrapper = panel(tree_(VALUED, { editable: false, reviewable: false, closed: "frozen" }));

    expect(wrapper.find(".value-section form").exists()).toBe(false);
    expect(wrapper.get(".value-list__words").text()).toBe("80 Unterrichtsstunden");
  });
});


describe("the placements of the node chosen", () => {
  const SPECIFICATIONS = [{ id: "ba", title: "Bachelor", variants: [] }];

  function panel(row: Row, tree = tree_(NODES, { specifications: SPECIFICATIONS })): VueWrapper {
    const form = form_();
    form.node.push(field("obligation", "concept", [value_(CV + "obl_binding", "verbindlich")]));
    shown = mount(RowPanel, { props: { row, tree, form, documentId: "d1" }, attachTo: document.body });
    return shown;
  }

  it("stand under a node's values, a draft of them open to the leave guard; a statement has none", async () => {
    const wrapper = panel(ROW);

    expect(wrapper.get(".node-placements h3").text()).toBe("Verwendungen");
    await wrapper.get(".node-placements__add").trigger("click");
    expect(wrapper.emitted("dirty")?.at(-1)).toEqual([true]);

    const said = rowsOf([node_("s", { statements: [statement_("s1")] })]).get("statement:s1") as Row;
    shown?.unmount();
    expect(panel(said).find(".node-placements").exists()).toBe(false);
  });

  it("have the tree read again once saved", async () => {
    const [first] = NODES;
    if (!first) throw new Error("no node");
    const { statements, children, ...row } = first;
    void [statements, children];
    vi.spyOn(api, "setNodePlacements").mockResolvedValue({ ...row, revision: 2 });
    const wrapper = panel(ROW);
    await wrapper.get(".node-placements__add").trigger("click");
    const obligation = wrapper.findAll(".node-placements select").at(-1);
    expect(obligation).toBeDefined();
    await obligation?.setValue(CV + "obl_binding");
    await wrapper.get(".node-placements form").trigger("submit");
    await flushPromises();

    expect(wrapper.emitted("changed")).toHaveLength(1);
  });

  it("go on from the revision the node's own review left, under a draft opened before it", async () => {
    const [first] = NODES;
    if (!first) throw new Error("no node");
    const { statements, children, ...row } = first;
    void [statements, children];
    vi.spyOn(api, "setReview").mockResolvedValue({ revisions: [{ id: "a", revision: 2 }], nodes: [] });
    const set = vi.spyOn(api, "setNodePlacements").mockResolvedValue({ ...row, revision: 3 });
    const wrapper = panel(ROW);
    await wrapper.get(".node-placements__add").trigger("click");
    await wrapper.findAll(".node-placements select").at(-1)?.setValue(CV + "obl_binding");

    const own = wrapper.findAll("[role=group]").find((one) => one.text().startsWith(t("documents.tree.review.label")));
    await own?.findAll("button")[1]?.trigger("click");
    await flushPromises();
    await wrapper.get(".node-placements form").trigger("submit");
    await flushPromises();

    expect(set).toHaveBeenCalledWith("a", 2, [expect.objectContaining({ obligation: CV + "obl_binding" })]);
  });

  it("say a placement gone as its values are saved, in its own words: the tree is read again, the node kept", async () => {
    const placed = {
      id: "p1", node_id: "a", position: 1, specification_id: "ba", variant_id: null, in_node_id: null, obligation: CV + "obl_binding",
      grade_weight: null, iri: null, origin: CV + "orig_human", review_status: CV + "rev_proposed", revision: 1, values: noValues(),
    };
    const nodes = [node_("a", { fields: { original_title: "Optik", code: "LF 1" }, placements: [placed] })];
    vi.spyOn(api, "setPlacementValues").mockRejectedValue(new api.ApiError("server", 404, "no_placement", "Gone."));
    const wrapper = panel(rowsOf(nodes).get("node:a") as Row, tree_(nodes, { specifications: SPECIFICATIONS }));
    const values = wrapper.findAll(".node-placements .value-section")[0];
    const add = values?.findAll("button").find((one) => one.text() === t("documents.tree.values.add.workloads"));
    await add?.trigger("click");
    await values?.get("input").setValue("5");
    await values?.findAll("select")[0]?.setValue(CV + "unit_lesson");
    await values?.get("form").trigger("submit");
    await flushPromises();

    expect(api.setPlacementValues).toHaveBeenCalledTimes(1);
    expect(wrapper.get(".row-panel__status").text()).toBe(t("documents.tree.placements.gone"));
    expect(wrapper.emitted("changed")).toHaveLength(1);
    expect(wrapper.emitted("gone")).toBeUndefined();
    expect(document.activeElement).toBe(wrapper.get("h2").element);
  });

  it("go on from the node's revision a review of its value moved, not from the value's own", async () => {
    const workload = {
      id: "w1", origin: CV + "orig_human", review_status: CV + "rev_proposed", revision: 1, amount: 80, amount_to: null,
      unit: CV + "unit_lesson", workload_kind: null, is_recommendation: false, minutes_per_unit: null, total: false, periods: [],
    };
    const nodes = [node_("a", { revision: 4, fields: { original_title: "Optik", code: "LF 1" }, values: { ...noValues(), workloads: [workload] } })];
    const [first] = nodes;
    if (!first) throw new Error("no node");
    const { statements, children, ...row } = first;
    void [statements, children];
    vi.spyOn(api, "setReview").mockResolvedValue({ revisions: [{ id: "w1", revision: 2 }], nodes: [{ id: "a", revision: 5 }] });
    const set = vi.spyOn(api, "setNodePlacements").mockResolvedValue({ ...row, revision: 6 });
    const wrapper = panel(rowsOf(nodes).get("node:a") as Row, tree_(nodes, { specifications: SPECIFICATIONS }));
    await wrapper.get(".node-placements__add").trigger("click");
    await wrapper.findAll(".node-placements select").at(-1)?.setValue(CV + "obl_binding");

    await wrapper.get(".value-section [role=group]").findAll("button")[1]?.trigger("click");
    await flushPromises();
    await wrapper.get(".node-placements form").trigger("submit");
    await flushPromises();

    expect(set).toHaveBeenCalledWith("a", 5, [expect.objectContaining({ obligation: CV + "obl_binding" })]);
  });
});

describe("the interpretation of the row chosen", () => {
  const TREE = [node_("a", { statements: [statement_("s1"), statement_("s2"), statement_("s3")] })];
  const row = (key: RowKey) => rowsOf(TREE).get(key) as Row;

  it("is read for that row alone, in the panel, open to change or not", async () => {
    shown = mount(RowPanel, {
      props: { row: null, tree: tree_(TREE, { editable: false, closed: "frozen" }), form: form_(), documentId: "d1" },
      attachTo: document.body,
    });
    expect(api.getStatementInterpretation).not.toHaveBeenCalled();

    await shown.setProps({ row: row("statement:s2") });
    await flushPromises();
    expect(vi.mocked(api.getStatementInterpretation).mock.calls).toEqual([["d1", "s2"]]);
    expect(shown.get(".row-interpretation").text()).toContain(t("interpretation.row.beside"));

    await shown.setProps({ row: row("node:a") });
    await flushPromises();
    expect(vi.mocked(api.getNodeInterpretation).mock.calls).toEqual([["d1", "a"]]);
    expect(api.getStatementInterpretation).toHaveBeenCalledTimes(1);
  });

  it("tells a review that failed after another row was chosen in the panel's own line", async () => {
    vi.mocked(api.getStatementInterpretation).mockImplementation(() => Promise.resolve(readOf()));
    const answer = deferred<{ revisions: [] }>();
    vi.spyOn(api, "reviewInterpretation").mockReturnValue(answer.promise);
    shown = mount(RowPanel, {
      props: { row: row("statement:s1"), tree: tree_(TREE), form: form_(), documentId: "d1" },
      global: { plugins: [router] },
      attachTo: document.body,
    });
    await flushPromises();
    await shown.findAll(".decompositions button").find((one) => one.text() === "Bestätigt")?.trigger("click");

    await shown.setProps({ row: row("node:a") });
    answer.reject(new api.ApiError("network", 0));
    await flushPromises();

    expect(shown.get(".row-panel__status").text()).toContain("Aussage s1");
    expect(shown.get(".row-panel__status").text()).toContain(t("interpretation.row.reviewFailed"));
  });
});
