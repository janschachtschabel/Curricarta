import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { CurriculumDocument } from "@/api";
import DocumentFacts from "@/components/DocumentFacts.vue";
import DocumentOutdated from "@/components/DocumentOutdated.vue";
import { router } from "@/router";

import { violations } from "./axe";
import { documentOf } from "./documentFixtures";

const CURRENT = { id: "d9", iri: "https://example.org/kk/doc/x", edition: "2021", revision: 2 };
const notice = (changes: Partial<CurriculumDocument>) => mount(DocumentOutdated, { props: { document: documentOf(changes) }, global: { plugins: [router] } });

describe("what took a document's place", () => {
  it("is said with the way to the one that counts now", async () => {
    const wrapper = notice({ superseded: true, current: CURRENT });

    expect(wrapper.text()).toContain("Dieser Lehrplan ist nicht mehr aktuell: Er ist durch eine neuere Ausgabe ersetzt.");
    expect(wrapper.get("a").text()).toBe("Zum aktuellen Lehrplan (Ausgabe 2021, Revision 2)");
    expect(wrapper.get("a").attributes("href")).toBe("/dokumente/d9");
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("names the later revision, and an edition only where there is one", () => {
    const wrapper = notice({ newer_revision: 2, current: { ...CURRENT, edition: null } });
    expect(wrapper.text()).toContain("durch die neuere Revision 2 ersetzt.");
    expect(wrapper.get("a").text()).toBe("Zum aktuellen Lehrplan (Revision 2)");
    expect(notice({ newer_revision: 2, superseded: true, current: CURRENT }).text()).toContain("durch die neuere Revision 2 ersetzt und durch eine neuere Ausgabe ersetzt.");
  });

  // to who only reads it, no notice says which revision it is
  it("leaves its revision to be read with its edition", () => {
    const facts = (revision: number) =>
      mount(DocumentFacts, { props: { document: documentOf({ edition: "2021", revision }), sourceHidden: true } }).findAll("dd").map((one) => one.text());
    expect(facts(2)).toContain("2021, Revision 2");
    expect(facts(1)).toContain("2021");
  });

  it("is nothing where none did, and has no way where none counts now", () => {
    expect(notice({}).html()).toBe("<!--v-if-->");
    // an API of the image before does not say it
    expect(notice({ superseded: undefined, newer_revision: undefined, current: undefined }).html()).toBe("<!--v-if-->");
    const alone = notice({ superseded: true, current: null });
    expect(alone.text()).toContain("durch eine neuere Ausgabe ersetzt");
    expect(alone.find("a").exists()).toBe(false);
  });
});
