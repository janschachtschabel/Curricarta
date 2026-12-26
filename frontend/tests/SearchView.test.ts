import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";
import SearchView from "@/views/SearchView.vue";

import { violations } from "./axe";
import { deferred } from "./registerEntries";
import { foundDocument, searchPage } from "./searchFixtures";

let shown: VueWrapper | null = null;

async function open(): Promise<VueWrapper> {
  shown = mount(SearchView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

async function search(wrapper: VueWrapper, words: string): Promise<void> {
  await wrapper.get("input[type=search]").setValue(words);
  await wrapper.get("form").trigger("submit");
  await flushPromises();
}

const titles = (wrapper: VueWrapper) => wrapper.findAll("h3 a").map((one) => one.text());
const said = (wrapper: VueWrapper) => wrapper.get("[data-test=said]").text();

beforeEach(async () => {
  vi.restoreAllMocks();
  api.setToken("curricarta_token");
  setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
  await router.push("/");
  await router.push({ name: "search" });
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  clearSession();
  api.clearToken();
  document.body.innerHTML = "";
});

describe("the search in the wording", () => {
  it("asks nothing before somebody searches, and says how it searches", async () => {
    const asked = vi.spyOn(api, "searchWording");
    const wrapper = await open();

    expect(asked).not.toHaveBeenCalled();
    for (const key of ["wording", "stems", "begun", "compounds"]) expect(wrapper.text()).toContain(t(`wordingSearch.help.${key}`));
    expect(wrapper.get(".search-help a").attributes("href")).toBe("/dokumente");
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("shows what is found and says what was searched", async () => {
    const asked = vi.spyOn(api, "searchWording").mockResolvedValue(searchPage([foundDocument("d1"), foundDocument("d2", "Chemie")]));
    const wrapper = await open();
    await search(wrapper, "  Brechung ");

    expect(asked).toHaveBeenCalledExactlyOnceWith({ q: "Brechung" }, { limit: 20 });
    expect(titles(wrapper)).toEqual(["Lehrplan Physik", "Chemie"]);
    expect(said(wrapper)).toBe("Gefunden in 2 Lehrplänen.");
    expect(wrapper.get("[data-test=searched]").text()).toBe(
      "Im Wortlaut durchsucht: 31 Lehrpläne. Von 112 weiteren nur die Überschriften, weil ihr Text hier nicht gezeigt werden darf.",
    );
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("names the plans not searchable yet, and the drafts left out", async () => {
    vi.spyOn(api, "searchWording").mockResolvedValue(searchPage([], { searched_whole: 1, searched_titles: 0, not_searchable: 2, drafts_left_out: 1 }));
    const wrapper = await open();
    await search(wrapper, "Optik");

    expect(wrapper.get("[data-test=searched]").text()).toBe(
      "Im Wortlaut durchsucht: 1 Lehrplan. Noch nicht durchsuchbar: 2 Lehrpläne. " +
        "Von deinen Entwürfen ist 1 nicht durchsucht: Eine Suche liest höchstens die zehn zuletzt geänderten und nur eine begrenzte Menge Text.",
    );
  });

  it("the_term_is_not_in_the_address", async () => {
    vi.spyOn(api, "searchWording").mockResolvedValue(searchPage([foundDocument("d1")]));
    const kept = [vi.spyOn(Storage.prototype, "setItem")];
    const wrapper = await open();
    await wrapper.get("select").setValue("DE-TH");
    await search(wrapper, "Geheimwort");

    expect(window.location.href).not.toContain("Geheimwort");
    expect(router.currentRoute.value.fullPath).toBe("/suche");
    expect(document.title).not.toContain("Geheimwort");
    expect(wrapper.get("h2").text()).toBe("Ergebnis für „Geheimwort“");
    for (const call of kept.flatMap((one) => one.mock.calls)) expect(call.join()).not.toContain("Geheimwort");
    for (const link of wrapper.findAll("a")) expect(link.attributes("href")).not.toContain("Geheimwort");
    expect(JSON.stringify(window.history.state)).toContain("Geheimwort");
  });

  it("finds the search again on the way back, with its filters and as many as were shown", async () => {
    const found = Array.from({ length: 20 }, (_, at) => foundDocument(`d${at}`));
    const further = found.map((one) => ({ ...one, id: `e${one.id}` }));
    const asked = vi
      .spyOn(api, "searchWording")
      .mockImplementation((_, { offset } = {}) => Promise.resolve(searchPage(offset ? further : found, { total_documents: 50 })));
    const first = await open();
    await first.get("select").setValue("DE-TH");
    await first.get("#search-subject").setValue("physik");
    await first.get("#search-stage").setValue("primary");
    await first.get("input[type=checkbox]").setValue(true);
    await search(first, "Brechung");
    await first.get("[data-test=more]").trigger("click");
    await flushPromises();
    first.unmount();
    asked.mockClear();

    const again = await open();

    expect(again.get<HTMLInputElement>("input[type=search]").element.value).toBe("Brechung");
    expect(again.get<HTMLSelectElement>("select").element.value).toBe("DE-TH");
    expect(again.get<HTMLSelectElement>("#search-subject").element.value).toBe("physik");
    expect(asked).toHaveBeenCalledExactlyOnceWith(
      { q: "Brechung", region: "DE-TH", subject: "physik", stage: "primary", mine: true },
      { limit: 40 },
    );
  });

  it("asks for no filter of the entry it does not offer", async () => {
    const left = { q: "Optik", region: "XX", sector: "school", subject: "ethik", stage: "higher", mine: 1, shown: 0, account: "0190-a" };
    window.history.replaceState({ ...window.history.state, wordingSearch: left }, "");
    const asked = vi.spyOn(api, "searchWording").mockResolvedValue(searchPage());
    await open();
    expect(asked).toHaveBeenCalledExactlyOnceWith({ q: "Optik", sector: "school" }, { limit: 20 });

    shown?.unmount();
    window.history.replaceState({ ...window.history.state, wordingSearch: { ...left, sector: "vocational", subject: "physik", stage: "primary" } }, "");
    asked.mockClear();
    await open();
    expect(asked).toHaveBeenCalledExactlyOnceWith({ q: "Optik", sector: "vocational" }, { limit: 20 });
  });

  it("finds it again after a reload, once the account is told", async () => {
    const asked = vi.spyOn(api, "searchWording").mockResolvedValue(searchPage());
    const first = await open();
    await search(first, "Brechung");
    first.unmount();
    asked.mockClear();
    clearSession();
    vi.spyOn(api, "getMe").mockResolvedValue({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });

    const again = await open();

    expect(again.get<HTMLInputElement>("input[type=search]").element.value).toBe("Brechung");
    expect(asked).toHaveBeenCalledOnce();
  });

  it("tells another account nothing of what was searched before it", async () => {
    const asked = vi.spyOn(api, "searchWording").mockResolvedValue(searchPage());
    const first = await open();
    await search(first, "Brechung");
    first.unmount();
    asked.mockClear();
    setSession({ id: "0190-b", name: "Andere", roles: ["nutzer"] });

    const again = await open();

    expect(again.get<HTMLInputElement>("input[type=search]").element.value).toBe("");
    expect(asked).not.toHaveBeenCalled();
  });

  it("searches again as a filter changes, once there was a search", async () => {
    const asked = vi.spyOn(api, "searchWording").mockResolvedValue(searchPage());
    const wrapper = await open();
    await wrapper.get("#search-sector").setValue("school");
    expect(asked).not.toHaveBeenCalled();
    await search(wrapper, "Optik");
    await wrapper.get("input[type=checkbox]").setValue(true);
    await flushPromises();

    expect(asked.mock.calls.map(([one]) => one)).toEqual([
      { q: "Optik", sector: "school" },
      { q: "Optik", sector: "school", mine: true },
    ]);
  });

  it("filters by subject and stage, of school alone", async () => {
    const asked = vi.spyOn(api, "searchWording").mockResolvedValue(searchPage());
    const wrapper = await open();
    const offered = (id: string) => wrapper.findAll(`#${id} option`).map((one) => one.text());
    expect(offered("search-subject")).toEqual(expect.arrayContaining(["jedes Fach", "Physik", "Philosophie/Ethik"]));
    expect(offered("search-subject"), "told under Philosophie/Ethik").not.toContain("Ethik");
    expect(offered("search-stage")).toEqual(["jede Stufe", "Primarstufe", "Sekundarstufe I", "Sekundarstufe II"]);
    expect(wrapper.get("#search-subject").attributes("aria-describedby")).toBe("search-school-hint");
    expect(wrapper.get("#search-school-hint").text()).toContain("nicht bekannt");
    await search(wrapper, "Optik");
    await wrapper.get("#search-subject").setValue("physik");
    await wrapper.get("#search-stage").setValue("lower_secondary");
    await wrapper.get("#search-sector").setValue("vocational");
    await flushPromises();

    expect(asked.mock.calls.map(([one]) => one)).toEqual([
      { q: "Optik" },
      { q: "Optik", subject: "physik" },
      { q: "Optik", subject: "physik", stage: "lower_secondary" },
      { q: "Optik", sector: "vocational" },
    ]);
    expect(wrapper.find("#search-subject").exists()).toBe(false);
    expect(wrapper.find("#search-stage").exists()).toBe(false);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("empty: says so where nothing is found, and where there is nothing to search", async () => {
    const asked = vi.spyOn(api, "searchWording").mockResolvedValueOnce(searchPage());
    const wrapper = await open();
    await search(wrapper, "Optik");
    expect(wrapper.get("h3").text()).toBe(t("wordingSearch.noneTitle"));
    expect(said(wrapper)).toBe(t("wordingSearch.noneTitle") + ".");
    // a title is found among the curricula, by the same words
    expect(wrapper.text()).toContain("Titel von Lehrplänen werden hier nicht durchsucht.");
    const way = wrapper.get("[data-test=to-curricula]");
    expect(way.text()).toBe("Unter „Lehrpläne“ nach „Optik“ suchen");
    expect(way.attributes("href")).toBe("/dokumente?suche=Optik");
    expect(await violations(wrapper.html())).toEqual([]);

    asked.mockResolvedValueOnce(searchPage([], { searched_whole: 0, searched_titles: 0 }));
    await search(wrapper, "Wärme");
    expect(wrapper.get("h3").text()).toBe(t("wordingSearch.nothingToSearchTitle"));
  });

  it("tells at the field that nothing was typed, or no word to search for", async () => {
    const asked = vi.spyOn(api, "searchWording").mockRejectedValue(new ApiError("server", 422, "only_stop_words"));
    const wrapper = await open();
    const field = wrapper.get<HTMLInputElement>("input[type=search]");
    const fault = () => wrapper.get(`#${field.attributes("aria-describedby")?.split(" ")[0]}`).text();
    await search(wrapper, "   ");
    expect(asked).not.toHaveBeenCalled();
    expect([field.attributes("aria-invalid"), fault()]).toEqual(["true", t("wordingSearch.missing")]);
    expect(document.activeElement).toBe(field.element);

    await search(wrapper, "der und");
    expect([field.attributes("aria-invalid"), fault()]).toEqual(["true", t("refusals.only_stop_words")]);
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(field.element.value).toBe("der und");
    expect(await violations(wrapper.html())).toEqual([]);

    asked.mockResolvedValue(searchPage());
    await search(wrapper, "Optik");
    expect(field.attributes("aria-invalid")).toBeUndefined();
  });

  it("error: says why, and tries again", async () => {
    const asked = vi.spyOn(api, "searchWording").mockRejectedValueOnce(new ApiError("server", 429, "too_many_searches", undefined, {}, 30));
    const wrapper = await open();
    await search(wrapper, "Optik");
    const alert = wrapper.get("[role=alert]");
    expect(alert.text()).toContain(t("wordingSearch.failed"));
    expect(alert.text()).toContain(t("refusals.too_many_searches"));
    expect(await violations(wrapper.html())).toEqual([]);

    asked.mockResolvedValueOnce(searchPage([foundDocument("d1")]));
    await alert.get("button").trigger("click");
    await flushPromises();
    expect(titles(wrapper)).toEqual(["Lehrplan Physik"]);
    expect(document.activeElement?.id).toBe("search-results");
  });

  it("shows further curricula, the keyboard at the first of them; one that does not come leaves the rest", async () => {
    const asked = vi
      .spyOn(api, "searchWording")
      .mockResolvedValueOnce(searchPage([foundDocument("d1", "A")], { total_documents: 2 }))
      .mockRejectedValueOnce(new ApiError("network", 0))
      .mockResolvedValueOnce(searchPage([foundDocument("d2", "B")], { total_documents: 2, offset: 1 }));
    const wrapper = await open();
    await search(wrapper, "Optik");
    await wrapper.get("[data-test=more]").trigger("click");
    await flushPromises();
    expect(titles(wrapper)).toEqual(["A"]);
    expect(wrapper.text()).toContain(t("wordingSearch.moreFailed"));

    await wrapper.get("[data-test=more]").trigger("click");
    await flushPromises();
    expect(asked).toHaveBeenLastCalledWith({ q: "Optik" }, { offset: 1 });
    expect(titles(wrapper)).toEqual(["A", "B"]);
    expect(wrapper.text()).not.toContain(t("wordingSearch.moreFailed"));
    expect(document.activeElement?.textContent).toContain("B");
    expect(wrapper.find("[data-test=more]").exists()).toBe(false);
  });

  it("names what was searched, not what is typed or still searched for", async () => {
    const slow = deferred<api.SearchPage>();
    vi.spyOn(api, "searchWording").mockResolvedValueOnce(searchPage([foundDocument("d1")])).mockReturnValueOnce(slow.promise);
    const wrapper = await open();
    await search(wrapper, " Optik ");
    await search(wrapper, "Wärme");
    expect(wrapper.get("#search-results").text()).toBe("Ergebnis für „Optik“");
    slow.resolve(searchPage([foundDocument("d2")]));
    await flushPromises();
    await wrapper.get("input[type=search]").setValue("Akustik");
    expect(wrapper.get("#search-results").text()).toBe("Ergebnis für „Wärme“");
  });

  it("says what to do where the search takes too long", async () => {
    vi.spyOn(api, "searchWording").mockRejectedValue(new ApiError("server", 503, "search_too_long"));
    const wrapper = await open();
    await search(wrapper, "Optik");
    expect(wrapper.get("[role=alert]").text()).toContain("Such mit weniger oder selteneren Wörtern, oder grenz die Suche mit einem Filter ein.");
  });

  it("writes into no other page's entry where further curricula come after it was left", async () => {
    const asked = vi.spyOn(api, "searchWording").mockResolvedValueOnce(searchPage([foundDocument("d1")], { total_documents: 2 }));
    const wrapper = await open();
    await search(wrapper, "Optik");
    const slow = deferred<api.SearchPage>();
    asked.mockReturnValueOnce(slow.promise);
    await wrapper.get("[data-test=more]").trigger("click");
    wrapper.unmount();
    window.history.replaceState({ other: true }, "");
    slow.resolve(searchPage([foundDocument("d2")], { total_documents: 2, offset: 1 }));
    await flushPromises();
    expect(window.history.state).toEqual({ other: true });
  });

  it("searches nothing where the account is told after the page was left", async () => {
    const asked = vi.spyOn(api, "searchWording").mockResolvedValue(searchPage());
    const first = await open();
    await search(first, "Optik");
    first.unmount();
    asked.mockClear();
    clearSession();
    const told = deferred<api.Me>();
    vi.spyOn(api, "getMe").mockReturnValue(told.promise);
    (await open()).unmount();
    told.resolve({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
    await flushPromises();
    expect(asked).not.toHaveBeenCalled();
  });

  it("shows the last search's answer, whichever comes last", async () => {
    const slow = deferred<api.SearchPage>();
    vi.spyOn(api, "searchWording")
      .mockReturnValueOnce(slow.promise)
      .mockResolvedValueOnce(searchPage([foundDocument("d2", "Zweite")]));
    const wrapper = await open();
    await search(wrapper, "erste");
    expect(wrapper.find("[aria-busy=true], .loading").exists()).toBe(true);
    await search(wrapper, "zweite");
    slow.resolve(searchPage([foundDocument("d1", "Erste")]));
    await flushPromises();

    expect(titles(wrapper)).toEqual(["Zweite"]);
  });
});
