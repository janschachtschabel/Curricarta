// The line that says what the last decision did, at the viewport's end (ConceptSaid.vue).
import { mount } from "@vue/test-utils";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { nextTick } from "vue";
import { afterEach, describe, expect, it, vi } from "vitest";

import ConceptSaid from "@/components/ConceptSaid.vue";
import { messages } from "@/i18n/de";

import { observeResizes } from "./resizeObservers";
import { SRC, cssRules, stylesOf } from "./sources";

afterEach(() => vi.unstubAllGlobals());

describe("the line of what was done", () => {
  it("tells its height as it changes, so what the keyboard goes to stays clear of it", async () => {
    const resized = observeResizes();
    const wrapper = mount(ConceptSaid, { props: { said: "Getan.", link: true } });
    Object.defineProperty(wrapper.element, "offsetHeight", { value: 93, configurable: true });
    resized();
    await nextTick();

    expect(wrapper.emitted("height")?.pop()).toEqual([93]);
  });

  it("shortens a long text for the eye alone, and opens it", async () => {
    const resized = observeResizes();
    const long = "Spannung ".repeat(100).trim();
    const wrapper = mount(ConceptSaid, { props: { said: long, link: false } });
    expect(wrapper.find("button").exists()).toBe(false);
    const text = wrapper.get("[role=status]");
    expect(text.text()).toBe(long);
    Object.defineProperty(text.element, "scrollHeight", { value: 300, configurable: true });
    Object.defineProperty(text.element, "clientHeight", { value: 48, configurable: true });
    resized();
    await nextTick();

    await wrapper.get("button").trigger("click");
    expect(wrapper.get("button").attributes("aria-expanded")).toBe("true");
    expect(text.classes()).toContain("concept-said__text--open");
    await wrapper.setProps({ said: "Getan." });
    expect(text.classes()).not.toContain("concept-said__text--open");
  });

  it.each([
    ["alignments", messages.alignments.said],
    ["concepts", messages.conceptReview.said],
  ])("says of %s what was done before any name, which may fill the lines shown", (_, said) => {
    const sentences = Object.values(said).filter((one) => /\{(name|target|other)\}/.test(one));
    expect(sentences.length).toBeGreaterThan(5);
    for (const one of sentences) expect(one).toMatch(/^[A-ZÄÖÜ][^„{]{4,50}: „/);
  });

  it("takes few lines, never the viewport, and none of it where that is low; a narrow one shows it too", () => {
    const styles = stylesOf(readFileSync(join(SRC, "components", "ConceptSaid.vue"), "utf8"));
    const body = (selector: string) => cssRules(styles).find(({ selectors }) => selectors.includes(selector))?.body ?? "";
    expect(body(".concept-said__text")).toMatch(/-webkit-line-clamp:\s*2/);
    expect(body(".concept-said--shown")).toMatch(/max-block-size:\s*\d+vh/);
    expect(/@media \(max-height: 479\.98px\) \{([\s\S]*?)\n\}/.exec(styles)?.[1]).toMatch(/position:\s*static/);
    const view = stylesOf(readFileSync(join(SRC, "views", "ConceptReviewView.vue"), "utf8"));
    expect(view).toMatch(/scroll-margin-block-end:\s*calc\(var\(--said-height/);
    expect(view).toMatch(/@media \(max-height: 479\.98px\)/);
    expect(styles + view).not.toContain("max-width: 40rem");
  });
});
