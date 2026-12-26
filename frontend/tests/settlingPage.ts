// The page "Freigabe in Reihe" against a server that keeps what it is sent; every curriculum is invented.
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { expect, vi } from "vitest";

import * as api from "@/api";
import type { SettlingRow } from "@/api";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";
import SettlingView from "@/views/SettlingView.vue";

import { describeViolations, violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { countsOf, pageOf } from "./settlingFixtures";

export const server = { rows: [] as SettlingRow[], iriBase: true, editions: [] as api.CurriculumDocument[] };
export const change = (id: string, changes: Partial<SettlingRow>): void => {
  server.rows = server.rows.map((row) => (row.id === id ? { ...row, ...changes } : row));
};

let shown: VueWrapper | null = null;
let now = 10_000;

/** The timers alone: the clock a stray press is told by is the one `wait` turns. */
export const fakeTimers = () => vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });

export function beginSettling(rows: SettlingRow[]): void {
  vi.restoreAllMocks();
  fakeTimers();
  vi.spyOn(performance, "now").mockImplementation(() => now);
  setSession({ id: "a2", name: "Redakteurin", roles: ["redaktion"] });
  api.setToken("synthetic");
  Object.assign(server, { rows, iriBase: true, editions: [] });
  vi.spyOn(api, "listSettling").mockImplementation(({ state, documents, region, sector, proposals = true, limit = 50, offset = 0 } = {}) => {
    const all = server.rows.filter(
      (row) =>
        (!documents?.length || documents.includes(row.id)) &&
        (!region || row.regions.includes(region)) && (!sector || row.sector === sector),
    );
    const found = all.filter((row) => !state || row.state === state);
    const counts = documents?.length || !proposals ? null : countsOf(all);
    return Promise.resolve(pageOf(found.slice(offset, offset + limit), { total: found.length, limit, offset, counts, iri_base: server.iriBase }));
  });
  vi.spyOn(api, "listWorkDocuments").mockImplementation((work) => Promise.resolve(server.editions.filter((one) => one.work?.id === work)));
  vi.spyOn(api, "freezeDocument").mockImplementation((id) => {
    change(id, { state: "frozen" });
    return Promise.resolve(documentOf({ id }));
  });
  vi.spyOn(api, "publishDocument").mockImplementation((id) => {
    server.rows = server.rows.filter((row) => row.id !== id);
    return Promise.resolve(documentOf({ id }));
  });
  vi.spyOn(api, "setWork").mockImplementation((id) => {
    const work = { id: `made-${id}`, title: "Physik", region: "DE-NW", short_title: "physik-gymnasium-5-10", iri: null };
    change(id, { work });
    return Promise.resolve(documentOf({ id, work }));
  });
  vi.spyOn(api, "editDocument").mockResolvedValue(documentOf());
  vi.spyOn(api, "startDocumentCheck").mockImplementation((id) => {
    change(id, { state: "checking", missing: [], proposal: null });
    return Promise.resolve({} as api.Job);
  });
}

export async function settle(): Promise<void> {
  await flushPromises();
  await flushPromises();
}

export async function openSettling(address = "/freigabe"): Promise<VueWrapper> {
  await router.push(address);
  // under a router-view, as the leave question is asked by the route's own component
  shown = mount({ components: { SettlingView }, template: "<main id='main' tabindex='-1'><RouterView /></main>" }, { global: { plugins: [router] }, attachTo: document.body });
  await settle();
  return shown;
}

export async function endSettling(): Promise<void> {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
  vi.restoreAllMocks();
  api.clearToken();
  clearSession();
  document.body.innerHTML = "";
  await router.push("/");
}

/** Time passes: the timers, and the clock a stray press is told by. */
export async function wait(ms: number): Promise<void> {
  now += ms;
  await vi.advanceTimersByTimeAsync(ms);
  await settle();
}

export const rowBox = (wrapper: VueWrapper, title: string) => {
  const found = wrapper.findAll<HTMLInputElement>("[data-test=choose]").find((one) => one.attributes("aria-label")?.includes(title));
  if (!found) throw new Error(`no box ${title}`);
  return found;
};
export async function choose(wrapper: VueWrapper, ...titles: string[]): Promise<void> {
  for (const title of titles) await rowBox(wrapper, title).trigger("click");
}
/** Pressed as a person does, a moment after what stood there before. */
export async function press(wrapper: VueWrapper, test: string): Promise<void> {
  await wait(1000);
  await wrapper.get(`[data-test=${test}]`).trigger("click");
  await settle();
}
export const said = (wrapper: VueWrapper): string => wrapper.get("[data-test=settling-status]").text();

/** axe over the page as it stands. */
export const checkAxe = async (whole: string) => {
  // without its main region: the page itself still stands in the document
  const html = whole.replace(/^<main[^>]*>|<\/main>$/g, "");
  vi.useRealTimers();
  expect(describeViolations((await violations(html)) as never)).toEqual("");
};
