/** The page of one concept (plan M3d A1): what every account reads of it, where it leads, and what it never asks. */
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter, RouterView, type Router } from "vue-router";

import * as api from "@/api";
import { ApiError, type Concept } from "@/api";
import AlignmentItem from "@/components/AlignmentItem.vue";
import { t } from "@/i18n/de";
import { router as appRouter } from "@/router";
import ConceptView from "@/views/ConceptView.vue";

import { BROAD, CLOSE, LABELS, alignmentOf, introductionOf, proposalOf } from "./alignmentFixtures";
import { describeViolations, violations } from "./axe";
import { conceptRead } from "./conceptReviewFixtures";
import { conceptOf } from "./interpretationFixtures";
import { deferred } from "./registerEntries";
import { CV } from "./treeFixtures";

const BLANK = { template: "<p></p>" };
const CONFIRMED = { review_status: CV + "rev_confirmed" };

let shown: VueWrapper | null = null;
let router: Router;

const linked = (changes: Partial<Concept> = {}) =>
  conceptRead("k1", "Spannung", {
    qualifier: "Elektrik",
    definition: "Antrieb eines erfundenen Stroms.",
    names: [
      { label: "elektrische Spannung", role: "alt", language: "de" },
      { label: "voltage", role: "alt", language: "en" },
      { label: "Spannkraft", role: "hidden", language: "de" },
      { label: "Seil", role: "counter", language: "de" },
    ],
    broader: [conceptOf("k2", "Elektrizität", { state: "confirmed" })],
    alignments: [alignmentOf("1", "Spannung (Eintrag)", CONFIRMED)],
    labels: LABELS,
    ...changes,
  });

async function open(id = "k1"): Promise<VueWrapper> {
  await router.push(`/konzepte/${id}`);
  shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

/** Where the link of these words leads. */
const leads = (wrapper: VueWrapper, words: string) =>
  wrapper.findAll("a").find((link) => link.text() === words)?.attributes("href");

beforeEach(() => {
  vi.restoreAllMocks();
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/konzepte/:id", name: "concept", component: ConceptView, props: true },
      { path: "/dokumente/:id", name: "document", component: BLANK },
    ],
  });
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

describe("a concept's page", () => {
  it("shows a concept's names, what is broader and its confirmed links", async () => {
    vi.spyOn(api, "getConcept").mockImplementation(() => Promise.resolve(linked()));
    const wrapper = await open();

    expect(wrapper.get("h1").text()).toBe("Spannung (Elektrik)");
    expect(document.title).toBe(`Spannung (Elektrik) · ${t("app.title")}`);
    expect(wrapper.get("[data-test=concept-facts]").text()).toBe("Inhalt, bestätigt");
    expect(wrapper.text()).toContain("Antrieb eines erfundenen Stroms.");
    expect(wrapper.findAll("[data-test=concept-names] li").map((name) => name.text())).toEqual(["elektrische Spannung", "voltage"]);
    expect(wrapper.get("[data-test=concept-names] [lang=en]").text()).toBe("voltage");
    // a former name is told as one; a word that tells another meaning apart is no name
    expect(wrapper.findAll("[data-test=concept-former] li").map((name) => name.text())).toEqual(["Spannkraft"]);
    expect(wrapper.text()).not.toContain("Seil");
    expect(leads(wrapper, "Elektrizität")).toBe("/konzepte/k2");

    const entry = wrapper.get("[data-test=concept-alignments] li").text();
    for (const words of ["Spannung (Eintrag)", t("alignments.systems.wikidata"), LABELS[CLOSE], t("interpretation.marks.machine.confirmed")]) {
      expect(entry).toContain(words);
    }
  });

  it("shows what Wikipedia says of a linked entry under that entry, open, and nothing at the others", async () => {
    const alignments = [alignmentOf("1", "Spannung (Eintrag)", { ...CONFIRMED, relation: BROAD }), alignmentOf("2", "Spannung (GND)", { ...CONFIRMED, system: "gnd" })];
    vi.spyOn(api, "getConcept").mockImplementation(() => Promise.resolve(linked({ alignments, introductions: { "1": introductionOf("Spannung") } })));
    const wrapper = await open();

    const [first, second] = wrapper.findAll("[data-test=concept-alignments] li");
    expect(first.get("blockquote").text()).toBe("Spannung ist ein erfundenes Wort.");
    expect(first.text()).toContain("erklärt den Eintrag, nicht das Konzept");
    expect(second.find("figure").exists()).toBe(false);
  });

  it("shows the links where the server, older than the page, tells of no introductions", async () => {
    const older = linked({ alignments: [alignmentOf("1", "Spannung (Eintrag)", CONFIRMED)], introductions: undefined });
    vi.spyOn(api, "getConcept").mockImplementation(() => Promise.resolve(older));
    const wrapper = await open();

    expect(wrapper.get("[data-test=concept-alignments] li").text()).toContain("Spannung (Eintrag)");
    expect(wrapper.find("figure").exists()).toBe(false);
  });

  describe("in the browser's title", () => {
    const LOADED = `Spannung (Elektrik) · ${t("app.title")}`;
    const UNKNOWN = `${t("app.titles.concept")} · ${t("app.title")}`;

    // the app's own router: it names the page on every move, one to a fragment too
    beforeEach(async () => {
      api.setToken("curricarta_token");
      vi.spyOn(api, "getConcept").mockImplementation((id) =>
        id === "k1" ? Promise.resolve(linked()) : Promise.reject(new ApiError("server", 404, "no_concept")),
      );
      await appRouter.push("/konzepte/k1");
    });

    afterEach(async () => {
      api.clearToken();
      await appRouter.push("/");
    });

    async function show(): Promise<void> {
      shown = mount(RouterView, { global: { plugins: [appRouter] }, attachTo: document.body });
      await flushPromises();
      expect(document.title).toBe(LOADED);
    }

    it("stays named once the way past the header was taken", async () => {
      await show();

      await appRouter.push("/konzepte/k1#main");
      await flushPromises();

      expect(document.title).toBe(LOADED);
    });

    it("is not named on the page of another that is not there", async () => {
      await show();

      await appRouter.push("/konzepte/k2");
      await flushPromises();

      expect(document.title).toBe(UNKNOWN);
    });

    it("is not named on the page it is left for", async () => {
      // mounted on its own, it stays when the address leaves it, as a leaving transition would keep it
      shown = mount(ConceptView, { props: { id: "k1" }, global: { plugins: [appRouter] }, attachTo: document.body });
      await flushPromises();

      await appRouter.push("/");
      await flushPromises();

      expect(document.title).toBe(`${t("app.titles.start")} · ${t("app.title")}`);
    });
  });

  it("leads from a competency to its content", async () => {
    const content = conceptOf("k3", "Stromstärke", { state: "confirmed" });
    vi.spyOn(api, "getConcept").mockResolvedValue(linked({ concept_class: "competency", content, broader: [], names: [], alignments: [] }));
    const wrapper = await open();

    expect(leads(wrapper, "Stromstärke")).toBe("/konzepte/k3");
    expect(wrapper.text()).toContain(t("conceptPage.noAlignments"));
    expect(wrapper.find("[data-test=concept-names]").exists()).toBe(false);
  });

  it("says what a merged concept went into and leads there", async () => {
    const read = vi.spyOn(api, "getConcept").mockImplementation((id) =>
      Promise.resolve(
        id === "k1"
          ? linked({ state: "merged", merged_into: conceptOf("k9", "Elektrische Spannung", { state: "confirmed" }) })
          : conceptRead("k9", "Elektrische Spannung"),
      ),
    );
    const wrapper = await open();

    expect(router.currentRoute.value.path).toBe("/konzepte/k1"); // led nowhere unasked
    const notice = wrapper.get("[data-test=concept-merged]");
    expect(notice.text()).toContain(t("conceptPage.merged"));

    await notice.get("a").trigger("click");
    await flushPromises();

    expect(read).toHaveBeenLastCalledWith("k9");
    expect(wrapper.get("h1").text()).toBe("Elektrische Spannung");
    expect(wrapper.find("[data-test=concept-merged]").exists()).toBe(false);
  });

  it("leads from a proposal to its document", async () => {
    vi.spyOn(api, "getConcept").mockResolvedValue(linked({ state: "proposed", document_id: "d1" }));
    const wrapper = await open();

    expect(wrapper.get("[data-test=concept-document]").text()).toContain(t("conceptPage.proposal"));
    expect(wrapper.get("[data-test=concept-document] a").attributes("href")).toBe("/dokumente/d1");
  });

  it("tells a missing and a hidden concept the same way", async () => {
    const told: string[] = [];
    // the server says 404 to both; an address that is no id at all is a 422
    for (const refusal of [new ApiError("server", 404, "no_concept"), new ApiError("server", 422, "invalid_request")]) {
      vi.spyOn(api, "getConcept").mockRejectedValue(refusal);
      const wrapper = await open();
      told.push(wrapper.html());
      expect(wrapper.text()).toContain(t("conceptPage.missingBody"));
      expect(wrapper.find("[role=alert]").exists()).toBe(false);
      wrapper.unmount();
    }

    expect(told[1]).toBe(told[0]);
  });

  it("drops the answer for a concept left meanwhile", async () => {
    const late = deferred<Concept>();
    vi.spyOn(api, "getConcept").mockImplementation((id) => (id === "k1" ? late.promise : Promise.resolve(conceptRead("k2", "Elektrizität"))));
    const wrapper = await open();
    await router.push("/konzepte/k2");
    await flushPromises();

    late.resolve(linked());
    await flushPromises();

    expect(wrapper.get("h1").text()).toBe("Elektrizität");
  });

  it("tries again after a failure, the keyboard on the heading once the button is gone", async () => {
    vi.spyOn(api, "getConcept").mockRejectedValueOnce(new ApiError("server", 503, "service_unavailable")).mockResolvedValue(linked());
    const wrapper = await open();
    const retry = wrapper.get("[role=alert] button");
    (retry.element as HTMLElement).focus();

    await retry.trigger("click");
    await flushPromises();

    expect(wrapper.get("h1").text()).toBe("Spannung (Elektrik)");
    expect(document.activeElement).toBe(wrapper.get("h1").element);
  });

  it("asks no address outside until a link is pressed", async () => {
    const asked = vi.fn((address: string) => Promise.resolve(new Response(JSON.stringify(linked()), { status: 200, headers: { "Content-Type": "application/json", "X-Asked": address } })));
    vi.stubGlobal("fetch", asked);
    const wrapper = await open();

    expect(asked.mock.calls.map(([address]) => address)).toEqual(["/api/v1/concepts/k1"]);
    expect(wrapper.findAll("img, iframe, script, link, object, embed")).toEqual([]);
    const outside = wrapper.findAll("a").filter((link) => /^https?:/.test(link.attributes("href") ?? ""));
    expect(outside.map((link) => [link.attributes("target"), link.attributes("rel")])).toEqual([["_blank", "noopener noreferrer"]]);
  });

  it.each([
    ["loading", () => new Promise<Concept>(() => undefined), "[role=status]"],
    ["failed", () => Promise.reject(new ApiError("server", 503, "service_unavailable")), "[role=alert]"],
    ["empty", () => Promise.reject(new ApiError("server", 404, "no_concept")), ".empty"],
    ["full", () => Promise.resolve(linked({ document_id: "d1", merged_into: conceptOf("k9", "Strom") })), "[data-test=concept-alignments]"],
  ])("has no accessibility violations: %s", async (_, answer, sign) => {
    vi.spyOn(api, "getConcept").mockImplementation(answer);
    const wrapper = await open();
    expect(wrapper.find(sign).exists()).toBe(true);

    const found = await violations(wrapper.html());

    expect(found, describeViolations(found)).toEqual([]);
  });
});

describe("an alignment to review", () => {
  it.each([
    ["content", ["/konzepte/k1"]],
    ["occupation", []], // no concept, so it has no page
  ] as const)("of the class %s leads to %j", (concept_class, pages) => {
    const item = proposalOf("1", "Spannung");
    item.concept.concept_class = concept_class;
    shown = mount(AlignmentItem, {
      props: { item, facts: { relations: [CLOSE], labels: LABELS }, acts: {} as never, twins: [], closed: true },
      global: { plugins: [router] },
    });

    expect(shown.get("h3").text()).toContain("Spannung");
    expect(shown.findAll("h3 a").map((link) => link.attributes("href"))).toEqual(pages);
  });
});
