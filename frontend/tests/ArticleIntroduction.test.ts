/** What Wikipedia says of an entry (plan M3d B4): cited as its words, wherever an entry is shown or chosen. */
import { mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";

import type { Introduction } from "@/api";
import { isolate } from "@/bidi";
import AlignmentEntry from "@/components/AlignmentEntry.vue";
import ArticleIntroduction from "@/components/ArticleIntroduction.vue";
import { SHORT_SIGNS, shortIntroduction } from "@/introductionWords";

import { BROAD, CLOSE, EXACT, introductionOf } from "./alignmentFixtures";
import { describeViolations, violations } from "./axe";

const NOT_CONCEPT = "Dieser Text erklärt den Eintrag, nicht das Konzept.";
let shown: VueWrapper | null = null;

function cited(introduction: Introduction, relation?: string): VueWrapper {
  shown = mount(ArticleIntroduction, { props: { introduction, relation }, attachTo: document.body });
  return shown;
}

/** An entry's words, without the marks that keep a name's direction to itself. */
const plain = (words: string) => words.replace(/[\u2068\u2069]/g, "").replace(/\s+/g, " ");

function entry(introduction: Introduction | null | undefined): VueWrapper {
  const props = { system: "wikidata" as const, iri: "http://www.wikidata.org/entity/Q900000001", label: "Spannung", version: "2026-12-01", introduction };
  shown = mount(AlignmentEntry, { props, attachTo: document.body });
  return shown;
}

afterEach(() => {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
});

describe("the introduction of an article", () => {
  it("names the article, the licence and that it is an excerpt", async () => {
    const wrapper = cited(introductionOf("Spannung (Erfindung)"));

    expect(wrapper.get("blockquote").text()).toBe("Spannung (Erfindung) ist ein erfundenes Wort.");
    const source = plain(wrapper.get("figcaption").text());
    expect(source).toContain("Auszug aus dem Artikel Wikipedia-Artikel „Spannung (Erfindung)“");
    expect(source).toContain("der Wikipedia, Stand 14.12.2026.");
    expect(source).toContain("Lizenz: CC BY-SA 4.0");
    const article = "https://de.wikipedia.org/wiki/Spannung_(Erfindung)";
    expect(wrapper.findAll("a").map((link) => [plain(link.text()), link.attributes("href")])).toEqual([
      // told from the entry's own link, which has the same name
      ["Wikipedia-Artikel „Spannung (Erfindung)“ (neuer Tab)", article],
      ["Autorinnen und Autoren des Artikels „Spannung (Erfindung)“ (neuer Tab)", `${article}?action=history`],
      ["CC BY-SA 4.0 (neuer Tab)", "https://creativecommons.org/licenses/by-sa/4.0/deed.de"],
    ]);
    for (const link of wrapper.findAll("a")) expect(link.attributes()).toMatchObject({ target: "_blank", rel: "noopener noreferrer" });
    const found = await violations(wrapper.html());
    expect(found, describeViolations(found)).toEqual([]);
  });

  it("leads to the history of an article whose title has signs of an address", () => {
    const wrapper = cited(introductionOf("Wer? & #1"));

    expect(wrapper.findAll("a")[1].attributes("href")).toBe("https://de.wikipedia.org/wiki/Wer%3F_%26_%231?action=history");
  });

  it("shows markup as signs", () => {
    const wrapper = cited(introductionOf("<b>Titel</b>", { text: "<img src=x onerror=alert(1)> & <b>fett</b>" }));

    expect(wrapper.get("blockquote").text()).toBe("<img src=x onerror=alert(1)> & <b>fett</b>");
    expect(wrapper.get("figcaption").text()).toContain("<b>Titel</b>");
    expect(wrapper.find("img, b").exists()).toBe(false);
  });

  it("keeps a text and a title written from right to left to themselves", () => {
    const wrapper = cited(introductionOf("كلمة", { text: "كلمة مخترعة." }));

    expect(wrapper.get("blockquote > bdi").text()).toBe("كلمة مخترعة.");
    for (const link of wrapper.findAll("a").slice(0, 2)) expect(link.text()).toContain(isolate("كلمة"));
  });

  it("ends as the server gave it", () => {
    expect(cited(introductionOf("Spannung", { text: "Ein Wort ohne …" })).get("blockquote").text()).toBe("Ein Wort ohne …");
  });

  it("says whose words they are beside a wider entry", async () => {
    const wrapper = cited(introductionOf("Spannung"), BROAD);
    expect(wrapper.text()).toContain(NOT_CONCEPT);

    for (const relation of [EXACT, CLOSE, undefined]) {
      await wrapper.setProps({ relation });
      expect(wrapper.text()).not.toContain(NOT_CONCEPT);
    }
  });
});

describe("an entry", () => {
  it("shows nothing where there is no introduction", () => {
    for (const none of [null, undefined]) {
      const wrapper = entry(none);
      expect(wrapper.find("figure").exists()).toBe(false);
      expect(wrapper.text()).not.toContain("Wikipedia");
      wrapper.unmount();
    }
    expect(entry(introductionOf("Spannung")).findAll("figure")).toHaveLength(1);
  });
});

describe("a short introduction", () => {
  it("is the whole text where that is short, as the server ended it", () => {
    for (const text of ["Kurz.", "Kurz …", "x".repeat(SHORT_SIGNS)]) expect(shortIntroduction(text)).toBe(text);
  });

  it("breaks off after a word and says so, within its length", () => {
    const short = shortIntroduction("Erfundenes, ".repeat(30));

    expect(short).toMatch(/Erfundenes …$/);
    expect([...short].length).toBeLessThanOrEqual(SHORT_SIGNS);
    expect([...short].length).toBeGreaterThan(SHORT_SIGNS - 20);
  });

  it("breaks no sign in two where no word ends", () => {
    const short = shortIntroduction("𝒳".repeat(300));

    expect(short).toBe(`${"𝒳".repeat(SHORT_SIGNS - 2)} …`);
  });
});
