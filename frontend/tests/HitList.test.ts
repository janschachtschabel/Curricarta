import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { FoundDocument } from "@/api";
import HitList from "@/components/HitList.vue";
import { t } from "@/i18n/de";
import { router } from "@/router";

import { violations } from "./axe";
import { foundDocument, pieces, sectionHit } from "./searchFixtures";

const list = (...documents: FoundDocument[]) => mount(HitList, { props: { documents }, global: { plugins: [router] } });

describe("the curricula a search found", () => {
  it("names each with its Land, issuer and edition, and leads to its page and to each section in the tree", async () => {
    const wrapper = list(foundDocument("d1", "Lehrplan Physik", { sections: 5, first: [sectionHit("n1"), sectionHit("n2", "Wellen")] }));

    expect(wrapper.get("h3 a").attributes("href")).toBe("/dokumente/d1");
    for (const words of ["Lehrplan Physik", "Nordrhein-Westfalen", "Schulbildung", "Ministerium", "2024"]) expect(wrapper.text()).toContain(words);
    expect(wrapper.text()).toContain(t("wordingSearch.hit.firstOf", { shown: 2, count: 5 }));
    const sections = wrapper.findAll("[data-test=section]");
    expect(sections.map((one) => one.get("a").attributes("href"))).toEqual([
      "/dokumente/d1/baum?zeile=node:n1",
      "/dokumente/d1/baum?zeile=node:n2",
    ]);
    expect(sections[0].text()).toContain("Sie beschreiben die Brechung des Lichts.");
    expect(sections[0].findAll("mark").map((one) => one.text())).toEqual(["Brechung"]);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("shows a text as text, whatever signs it holds", () => {
    const wrapper = list(foundDocument("d1", "<b>Plan</b>", { first: [sectionHit("n1", "<i>[Optik]</i>", "<img src=x> [<script>]")] }));

    expect(wrapper.find("b, i, img, script").exists()).toBe(false);
    expect(wrapper.get("h3").text()).toBe("<b>Plan</b>");
    expect(wrapper.findAll("mark").map((one) => one.text())).toEqual(["Optik", "<script>"]);
  });

  it("says where the headings alone were searched, and shows no excerpt then", () => {
    const wrapper = list(foundDocument("d1", "Plan", { wording_searched: false, first: [{ node_id: "n1", title: pieces("[Optik]"), excerpt: [] }] }));

    expect(wrapper.text()).toContain(t("wordingSearch.hit.titlesOnly"));
    expect(wrapper.find("[data-test=excerpt]").exists()).toBe(false);
    expect(list(foundDocument("d2")).text()).not.toContain(t("wordingSearch.hit.titlesOnly"));
  });

  it("says of the reader's own how they stand, and of an edition that another took its place", () => {
    const words = (changes: Partial<FoundDocument>) => list(foundDocument("d1", "Plan", changes)).findAll(".status-badge").map((one) => one.text());

    expect(words({})).toEqual([]);
    expect(words({ state: "draft" })).toEqual([t("wordingSearch.hit.draft")]);
    expect(words({ state: "frozen" })).toEqual([t("wordingSearch.hit.frozen")]);
    expect(words({ superseded: true })).toEqual(["durch eine neuere Ausgabe ersetzt"]);
    expect(words({ newer_revision: 3 })).toEqual(["durch die neuere Revision 3 ersetzt"]);
  });

  // two published ones of one IRI are both told to their owner, and would look alike
  it("names the revision of one that is not the first", () => {
    const facts = (revision: number) => list(foundDocument("d1", "Lehrplan", { revision })).get(".hits__facts").text();

    expect(facts(1)).not.toContain("Revision");
    expect(facts(2)).toContain("Revision 2");
  });

  it("names what has no title", () => {
    const wrapper = list(foundDocument("d1", null, { first: [sectionHit("n1", "")] }));

    expect(wrapper.get("h3").text()).toBe(t("wordingSearch.hit.untitled"));
    expect(wrapper.get("[data-test=section] a").text()).toBe(t("wordingSearch.hit.untitledSection"));
  });
});
