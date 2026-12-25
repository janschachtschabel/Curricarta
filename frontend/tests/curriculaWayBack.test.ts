// Back from a curriculum to the list of them (DocumentsView.vue, curriculaPlace.ts): by the page's link with the filter
// as it was, by the browser's own history as far down as it was.
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterView } from "vue-router";

import * as api from "@/api";
import { ApiError } from "@/api";
import { curriculaBack } from "@/curriculaPlace";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";

import { documentOf } from "./documentFixtures";

const ALL = Array.from({ length: 230 }, (_, at) =>
  documentOf({ id: `d${at + 1}`, title: `Lehrplan ${at + 1}`, own: false, may_edit: false, frozen_at: "2026-11-03T10:00:00Z", published_at: "2026-11-04T10:00:00Z" }),
);
let shown: VueWrapper | null = null;

async function go(delta: number): Promise<void> {
  const gone = new Promise((resolve) => window.addEventListener("popstate", resolve, { once: true }));
  router.go(delta);
  await gone;
  await flushPromises();
}

async function open(path: string): Promise<VueWrapper> {
  await router.push(path);
  shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const rows = (wrapper: VueWrapper) => wrapper.findAll("tbody tr");
async function follow(wrapper: VueWrapper, title: string): Promise<void> {
  await rows(wrapper).map((row) => row.get("a")).find((one) => one.text() === title)?.trigger("click");
  await flushPromises();
}
async function more(wrapper: VueWrapper, times: number): Promise<void> {
  for (let at = 0; at < times; at++) {
    await wrapper.get("[data-test=more]").trigger("click");
    await flushPromises();
  }
}

beforeEach(async () => {
  vi.restoreAllMocks();
  api.setToken("t");
  setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
  vi.spyOn(api, "pageDocuments").mockImplementation((_asked, { limit = 50, offset = 0 } = {}) =>
    Promise.resolve({ entries: ALL.slice(offset, offset + limit), total: ALL.length, limit, offset }),
  );
  // the document's own page is not what is read here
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

describe("back to the curricula", () => {
  it("by the browser: as many rows as were loaded, the keyboard at the one left by", async () => {
    const wrapper = await open("/dokumente?suche=Physik");
    await more(wrapper, 1);
    await follow(wrapper, "Lehrplan 65");
    expect(router.currentRoute.value.path).toBe("/dokumente/d65");

    await go(-1);

    expect(router.currentRoute.value.fullPath).toBe("/dokumente?suche=Physik");
    expect(rows(wrapper)).toHaveLength(100);
    expect(document.activeElement).toBe(rows(wrapper)[64].element);
  });

  it("not where a curriculum was opened in a tab of its own: the list was not left", async () => {
    const wrapper = await open("/dokumente");
    await rows(wrapper)[3].get("a").trigger("click", { ctrlKey: true });
    expect(window.history.state.curriculumRow).toBeUndefined();
    await rows(wrapper)[3].get("a").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/dokumente/d4");
  });

  it("no more than one reading gives, however many were loaded", async () => {
    const wrapper = await open("/dokumente");
    await more(wrapper, 4);
    expect(rows(wrapper)).toHaveLength(230);
    await follow(wrapper, "Lehrplan 65");

    await go(-1);

    expect(api.pageDocuments).toHaveBeenLastCalledWith({}, { limit: 200 });
    expect(document.activeElement).toBe(rows(wrapper)[64].element);
  });

  it("only once: read again at the same address, the list is at its start", async () => {
    const wrapper = await open("/dokumente");
    await more(wrapper, 1);
    await follow(wrapper, "Lehrplan 65");
    await go(-1);
    shown?.unmount();

    shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
    await flushPromises();

    expect(rows(shown)).toHaveLength(50);
  });

  it("by the page's link: with the filter, from the tree's side too, and not another account's", async () => {
    const wrapper = await open("/dokumente?suche=Physik&land=DE-NW");
    await follow(wrapper, "Lehrplan 1");
    expect(curriculaBack(router)).toBe("/dokumente?suche=Physik&land=DE-NW");
    await router.push("/dokumente/d1/baum");
    await router.push("/dokumente/d1");
    expect(curriculaBack(router)).toBe("/dokumente?suche=Physik&land=DE-NW");

    setSession({ id: "0190-b", name: "Andere", roles: ["nutzer"] });
    expect(curriculaBack(router)).toEqual({ name: "documents" });
  });

  it("by the page's link after a reload: as the browser's history names the list", async () => {
    setSession({ id: "0190-c", name: "Neu geladen", roles: ["nutzer"] }); // nothing kept of the list
    await router.push("/dokumente?bereich=school");
    await router.push("/dokumente/d1");

    expect(curriculaBack(router)).toBe("/dokumente?bereich=school");
  });
});
