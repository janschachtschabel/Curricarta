import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type CurriculumDocument, type DocumentList } from "@/api";
import { t } from "@/i18n/de";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";
import DocumentsView from "@/views/DocumentsView.vue";

import { violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { deferred } from "./registerEntries";

let shown: VueWrapper | null = null;

/** A published document as an account reads it that is neither its owner's nor an editor's. */
function published(id: string, title: string, changes: Partial<CurriculumDocument> = {}): CurriculumDocument {
  return documentOf({
    id,
    title,
    own: false,
    may_edit: false,
    edition: "2024",
    frozen_at: "2026-11-03T10:00:00Z",
    published_at: "2026-11-04T10:00:00Z",
    ...changes,
  });
}

function page(entries: CurriculumDocument[], total = entries.length, offset = 0): DocumentList {
  return { entries, total, limit: 50, offset };
}

async function open(query: Record<string, string> = {}): Promise<VueWrapper> {
  await router.push({ name: "documents", query });
  shown = mount(DocumentsView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const rows = (wrapper: VueWrapper) => wrapper.findAll("tbody tr");

beforeEach(() => {
  vi.restoreAllMocks();
  api.setToken("curricarta_token");
  setSession({ id: "0190-a", name: "Lehrkraft", roles: ["nutzer"] });
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  clearSession();
  api.clearToken();
  document.body.innerHTML = "";
});

describe("the page of curricula", () => {
  it("lists the curricula an account may read, page by page", async () => {
    const list = vi
      .spyOn(api, "pageDocuments")
      .mockResolvedValueOnce(page([published("d1", "Lehrplan Physik"), published("d2", "Lehrplan Chemie", { regions: ["DE"], edition: null })], 3))
      .mockResolvedValueOnce(page([published("d3", "Lehrplan Biologie")], 3, 2));
    const wrapper = await open();

    expect(list).toHaveBeenCalledWith({}, { limit: 50 });
    expect(rows(wrapper)).toHaveLength(2);
    const first = rows(wrapper)[0];
    expect(first.get("a").attributes("href")).toBe("/dokumente/d1");
    for (const words of ["Lehrplan Physik", "Nordrhein-Westfalen", "Schulbildung", "2024"]) expect(first.text()).toContain(words);
    // to who only reads, how it stands says the same in every row
    expect(first.text()).not.toContain("festgeschrieben");
    expect(wrapper.findAll("th").map((one) => one.text())).toEqual(["Titel", "Land", "Bildungsbereich", "Ausgabe"]);
    expect(rows(wrapper)[1].text()).toContain("Bund");
    expect(rows(wrapper)[1].text()).toContain(t("curricula.none"));
    expect(wrapper.text()).toContain(t("curricula.shown", { shown: 2, total: 3 }));

    await wrapper.get("[data-test=more]").trigger("click");
    await flushPromises();

    expect(list).toHaveBeenLastCalledWith({}, { offset: 2 });
    expect(rows(wrapper).map((row) => row.get("a").text())).toEqual(["Lehrplan Physik", "Lehrplan Chemie", "Lehrplan Biologie"]);
    expect(document.activeElement).toBe(rows(wrapper)[2].element);
    expect(wrapper.find("[data-test=more]").exists()).toBe(false);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("reads the list from its start where one was withdrawn meanwhile: the next page would leave one out", async () => {
    const list = vi
      .spyOn(api, "pageDocuments")
      .mockResolvedValueOnce(page([published("d1", "A"), published("d2", "B")], 4))
      .mockResolvedValueOnce(page([published("d4", "D")], 3, 2))
      .mockResolvedValueOnce(page([published("d2", "B"), published("d3", "C"), published("d4", "D")]));
    const wrapper = await open();

    await wrapper.get("[data-test=more]").trigger("click");
    await flushPromises();

    expect(list).toHaveBeenLastCalledWith({}, { limit: 52 });
    expect(rows(wrapper).map((row) => row.get("a").text())).toEqual(["B", "C", "D"]);
    expect(document.activeElement).toBe(rows(wrapper)[1].element);
  });

  it("says to the owner and the editors alone whether one is published", async () => {
    vi.spyOn(api, "pageDocuments").mockResolvedValue(
      page([
        published("d1", "Fremder"),
        published("d2", "Eigener", { own: true, may_edit: true }),
        published("d3", "Entwurf", { own: true, may_edit: true, frozen_at: null, published_at: null }),
        // its entry closed to its owner
        published("d4", "Geschlossen", { own: true }),
      ]),
    );
    const wrapper = await open();

    const badges = rows(wrapper).map((row) => (row.find("[data-test=published]").exists() ? row.get("[data-test=published]").text() : null));
    // among one's own, another's is said to be published: that is why it is there
    expect(badges).toEqual(["published", "published", "unpublished", "published"].map((one) => t(`curricula.${one}`)));
    expect(rows(wrapper)[0].text()).not.toContain("festgeschrieben");
    expect(rows(wrapper)[2].text()).toContain(t("curricula.draft"));
  });

  it("tells an outdated one from the one that took its place", async () => {
    vi.spyOn(api, "pageDocuments").mockResolvedValue(
      page([
        published("d3", "Geschichte", { edition: "2021", revision: 2 }),
        published("d2", "Geschichte", { edition: "2021", newer_revision: 2 }),
        published("d1", "Geschichte", { edition: "2009", superseded: true }),
      ]),
    );
    const wrapper = await open();

    expect(rows(wrapper).map((row) => row.findAll("td")[3].text().replace(/\s+/g, " "))).toEqual([
      "2021, Revision 2",
      "2021 durch die neuere Revision 2 ersetzt",
      "2009 durch eine neuere Ausgabe ersetzt",
    ]);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("names the Land of its work where a curriculum names none", async () => {
    const work = { id: "w1", title: "Werk", region: "DE-HE", short_title: "werk", iri: null };
    vi.spyOn(api, "pageDocuments").mockResolvedValue(
      page([published("d1", "A", { regions: [], work }), published("d2", "B", { regions: ["DE-NW"], work }), published("d3", "C", { regions: [], work: { ...work, region: null } })]),
    );
    const wrapper = await open();

    expect(rows(wrapper).map((row) => row.findAll("td")[1].text())).toEqual(["Hessen (Land des Werks)", "Nordrhein-Westfalen", "nicht angegeben"]);
  });

  it("names a document without a title by when it was made", async () => {
    vi.spyOn(api, "pageDocuments").mockResolvedValue(page([published("d1", "", { title: null })]));
    const wrapper = await open();

    expect(rows(wrapper)[0].get("a").text()).toMatch(/Dokument ohne Titel vom 29\.10\.2026/);
  });

  it("asks with the search, the Land and the sector, and keeps them in the address", async () => {
    const list = vi.spyOn(api, "pageDocuments").mockResolvedValue(page([published("d1", "Lehrplan Physik")]));
    const wrapper = await open();

    await wrapper.get("#curricula-search").setValue(" Physik ");
    expect(list).toHaveBeenCalledTimes(1); // sent, not at each sign
    await wrapper.get("form[role=search]").trigger("submit");
    await wrapper.get("#curricula-region").setValue("DE-NW");
    await wrapper.get("#curricula-sector").setValue("school");
    await flushPromises();

    expect(list).toHaveBeenLastCalledWith({ q: "Physik", region: "DE-NW", sector: "school" }, { limit: 50 });
    expect(router.currentRoute.value.query).toEqual({ suche: "Physik", land: "DE-NW", bereich: "school" });
  });

  it("finds the filter in the address again, and drops what it does not know", async () => {
    const list = vi.spyOn(api, "pageDocuments").mockResolvedValue(page([]));
    const wrapper = await open({ suche: "Physik", land: "DE-XX", bereich: "vocational" });

    expect(list).toHaveBeenCalledWith({ q: "Physik", sector: "vocational" }, { limit: 50 });
    expect(wrapper.get<HTMLSelectElement>("#curricula-sector").element.value).toBe("vocational");
    expect(wrapper.text()).toContain(t("curricula.noMatchTitle"));

    await router.push({ name: "documents" });
    await flushPromises();
    expect(list).toHaveBeenLastCalledWith({}, { limit: 50 });
  });

  it("lets the editors, who see all, look for what is published or not", async () => {
    setSession({ id: "0190-a", name: "Redaktion", roles: ["redaktion"] });
    const list = vi.spyOn(api, "pageDocuments").mockResolvedValue(page([published("d1", "Lehrplan Physik")]));
    const wrapper = await open({ freigabe: "nein" });

    expect(wrapper.get(".curricula-page__lead").text()).toBe("Alle Lehrpläne, auch die noch nicht freigegebenen. Welche freigegeben sind, steht beim Stand.");
    expect(list).toHaveBeenCalledWith({ published: false }, { limit: 50 });
    const select = wrapper.get<HTMLSelectElement>("#curricula-published");
    expect(select.findAll("option").map((one) => one.text())).toEqual(["alle", "freigegeben", "nicht freigegeben"]);
    expect(select.element.value).toBe("nein");

    await select.setValue("ja");
    await flushPromises();
    expect(list).toHaveBeenLastCalledWith({ published: true }, { limit: 50 });
    expect(router.currentRoute.value.query).toEqual({ freigabe: "ja" });

    await select.setValue("");
    await flushPromises();
    expect(list).toHaveBeenLastCalledWith({}, { limit: 50 });
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("offers who is no editor no such choice, nor takes one from the address", async () => {
    const list = vi.spyOn(api, "pageDocuments").mockResolvedValue(page([published("d1", "Lehrplan Physik")]));
    const wrapper = await open({ freigabe: "nein" });

    expect(wrapper.find("#curricula-published").exists()).toBe(false);
    expect(list).toHaveBeenCalledWith({}, { limit: 50 });
    expect(wrapper.get(".curricula-page__lead").text()).toBe("Alle Lehrpläne, die du lesen kannst: die freigegebenen und deine eigenen.");
  });

  // a filter of one Land does not find what is marked for all of them
  it("says at the Land where the curricula of all Länder are found", async () => {
    vi.spyOn(api, "pageDocuments").mockResolvedValue(page([]));
    const wrapper = await open();

    const select = wrapper.get("#curricula-region");
    expect(wrapper.get(`#${select.attributes("aria-describedby")}`).text()).toContain("„Bund“");
    expect(select.findAll("option").map((one) => one.text())).toContain("Bund");
  });

  it("says it loads, and that none is published yet", async () => {
    const answer = deferred<DocumentList>();
    vi.spyOn(api, "pageDocuments").mockReturnValue(answer.promise);
    const wrapper = await open();
    expect(wrapper.text()).toContain(t("states.loading"));
    expect(await violations(wrapper.html())).toEqual([]);

    answer.resolve(page([]));
    await flushPromises();

    expect(wrapper.text()).toContain("Noch ist kein Lehrplan freigegeben.");
    expect(wrapper.find("table").exists()).toBe(false);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("says that it did not load, and reads again at the retry, the keyboard at the heading", async () => {
    vi.spyOn(api, "pageDocuments")
      .mockRejectedValueOnce(new ApiError("network", 0))
      .mockResolvedValueOnce(page([published("d1", "Lehrplan Physik")]));
    const wrapper = await open();
    expect(wrapper.get("[role=alert]").text()).toContain(t("curricula.loadFailed"));
    expect(await violations(wrapper.html())).toEqual([]);

    (wrapper.get("[role=alert] button").element as HTMLElement).focus();
    await wrapper.get("[role=alert] button").trigger("click");
    await flushPromises();

    expect(rows(wrapper)).toHaveLength(1);
    expect(document.activeElement?.id).toBe("curricula-list");
  });

  it("keeps what it shows where a further page does not come", async () => {
    vi.spyOn(api, "pageDocuments")
      .mockResolvedValueOnce(page([published("d1", "Lehrplan Physik")], 2))
      .mockRejectedValueOnce(new ApiError("network", 0));
    const wrapper = await open();

    await wrapper.get("[data-test=more]").trigger("click");
    await flushPromises();

    expect(rows(wrapper)).toHaveLength(1);
    expect(wrapper.text()).toContain(t("curricula.moreFailed"));
  });
});
