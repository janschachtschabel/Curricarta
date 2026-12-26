// Back from a hit to the search (SearchView.vue, searchPlace.ts): the keyboard at the link it was left by.
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterView } from "vue-router";

import * as api from "@/api";
import { ApiError } from "@/api";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";

import { foundDocument, searchPage, sectionHit } from "./searchFixtures";

const FOUND = Array.from({ length: 25 }, (_, at) => foundDocument(`d${at + 1}`, `Lehrplan ${at + 1}`, { first: [sectionHit(`n${at + 1}`, "Optik")] }));
let shown: VueWrapper | null = null;

async function go(delta: number): Promise<void> {
  const gone = new Promise((resolve) => window.addEventListener("popstate", resolve, { once: true }));
  router.go(delta);
  await gone;
  await flushPromises();
}

/** The search done, with all that was found shown. */
async function searched(): Promise<VueWrapper> {
  await router.push("/suche");
  shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  await shown.get("input[type=search]").setValue("Optik");
  await shown.get("form").trigger("submit");
  await flushPromises();
  await shown.get("[data-test=more]").trigger("click");
  await flushPromises();
  return shown;
}

const link = (wrapper: VueWrapper, href: string) => wrapper.get(`.hits a[href="${href}"]`);

beforeEach(async () => {
  vi.restoreAllMocks();
  api.setToken("t");
  setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
  vi.spyOn(api, "searchWording").mockImplementation((_asked, { limit = 20, offset = 0 } = {}) =>
    Promise.resolve(searchPage(FOUND.slice(offset, offset + limit), { total_documents: FOUND.length, offset })),
  );
  // what is behind a hit is not what is read here
  vi.spyOn(api, "getDocument").mockRejectedValue(new ApiError("server", 404, "no_document"));
  await router.push("/");
});

afterEach(async () => {
  shown?.unmount();
  shown = null;
  await router.push("/");
  clearSession();
  api.clearToken();
  document.body.innerHTML = "";
});

describe("back to the search", () => {
  it.each(["/dokumente/d23", "/dokumente/d23/baum?zeile=node:n23"])("puts the keyboard on the hit left by: %s", async (href) => {
    const wrapper = await searched();
    await link(wrapper, href).trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toContain("/dokumente/d23");

    await go(-1);

    expect(wrapper.findAll("h3 a")).toHaveLength(25);
    expect(document.activeElement).toBe(link(wrapper, href).element);
  });

  it("not where the hit was opened in a tab of its own, and once alone", async () => {
    const wrapper = await searched();
    await link(wrapper, "/dokumente/d3").trigger("click", { ctrlKey: true });
    expect(JSON.stringify(window.history.state)).not.toContain('"hit"');

    await link(wrapper, "/dokumente/d3").trigger("click");
    await flushPromises();
    await go(-1);
    expect(document.activeElement).toBe(link(wrapper, "/dokumente/d3").element);
    expect(JSON.stringify(window.history.state)).not.toContain('"hit"');
  });

  it("leaves the keyboard where somebody has it by then", async () => {
    const wrapper = await searched();
    await link(wrapper, "/dokumente/d3").trigger("click");
    await flushPromises();
    let answer = (): void => undefined;
    vi.mocked(api.searchWording).mockReturnValueOnce(new Promise((resolve) => (answer = () => resolve(searchPage(FOUND)))));
    await go(-1);
    const field = wrapper.get<HTMLInputElement>("input[type=search]").element;
    field.focus();
    answer();
    await flushPromises();
    expect(document.activeElement).toBe(field);
  });
});
