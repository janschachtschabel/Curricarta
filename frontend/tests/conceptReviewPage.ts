// The editors' review of concepts mounted as its page is, for its tests: under a router, in the document.
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter, RouterView, type Router } from "vue-router";

import ConceptReviewView from "@/views/ConceptReviewView.vue";

let shown: VueWrapper | null = null;
const other = (words: string) => defineComponent({ render: () => h("p", words) });

export async function page(path = "/konzepte"): Promise<{ wrapper: VueWrapper; router: Router }> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/konzepte", name: "concepts", component: ConceptReviewView },
      { path: "/konzepte/:id", name: "concept", component: other("concept") },
      { path: "/dokumente/:id/baum", name: "documentTree", component: other("tree") },
      { path: "/elsewhere", name: "elsewhere", component: other("elsewhere") },
    ],
  });
  await router.push(path);
  shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return { wrapper: shown, router };
}

export function leavePage(): void {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
}

type Part = Pick<DOMWrapper<Element>, "findAll" | "text">;

export const items = (wrapper: VueWrapper) => wrapper.findAll("article");
/** The concepts proposed, by what their headings call them. */
export const names = (wrapper: VueWrapper) => wrapper.findAll("article h3 bdi").map((one) => one.text());
export const buttonNames = (part: Part) => part.findAll("button").map((one) => one.text());

/** The button that says `text`, as the page shows it. */
export function button(part: Part, text: string): DOMWrapper<HTMLButtonElement> {
  const found = part.findAll("button").find((one) => one.text() === text);
  if (!found) throw new Error(`no button "${text}" among ${buttonNames(part).join(" | ")}`);
  return found;
}

/** Presses it with the keyboard on it, as a person does. */
export async function press(part: Part, text: string): Promise<void> {
  const found = button(part, text);
  found.element.focus();
  await found.trigger("click");
  await flushPromises();
}

/** The control labelled `label`. */
export function field(part: Part, label: string): DOMWrapper<HTMLInputElement> {
  const found = part.findAll("label").find((one) => one.text().startsWith(label));
  return new DOMWrapper(document.getElementById(found?.attributes("for") ?? "") as HTMLInputElement);
}

export const OPENER = "Vor dem Bestätigen ändern";

/** Types into the control labelled `label`, an entry's closed fields opened first. */
export async function type(part: Part, label: string, value: string): Promise<void> {
  const opener = part.findAll("button").find((one) => one.text() === OPENER && one.attributes("aria-expanded") === "false");
  if (opener) await opener.trigger("click");
  await field(part, label).setValue(value);
}

export const said = (wrapper: VueWrapper) => wrapper.get("[data-test=said]").text().replace(/[\u2068\u2069]/g, "");
/** The words of a part without the isolates around a reader's text. */
export const words = (part: Part) => part.text().replace(/[\u2068\u2069]/g, "");
export const focused = () => document.activeElement?.textContent ?? "";
export const decisions = (wrapper: VueWrapper) => wrapper.get("section[aria-labelledby=concept-decisions]");
