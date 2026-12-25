// A confirmed concept linked by hand on its own page (plan M3d A2): the rows an editor decides in, what is kept while
// they are read again, and who is offered none of it. The decisions themselves are those of the review list, and so
// is their code (AlignmentReviewView.test.ts).
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { flushPromises, mount, type DOMWrapper, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, ref } from "vue";
import { createMemoryHistory, createRouter, RouterView, type Router } from "vue-router";

import * as api from "@/api";
import { ApiError, type Alignment, type Concept, type Role } from "@/api";
import { ALIGNED, useConceptAlignments } from "@/conceptAlignments";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";
import { clearSession, setSession } from "@/session";
import ConceptView from "@/views/ConceptView.vue";

import { BROAD, CLOSE, EXACT, LABELS, alignmentOf, conceptWith, entryOf, introductionOf, runOf } from "./alignmentFixtures";
import { button, buttonNames, field, items, press, said, words } from "./conceptReviewPage";
import { conceptRead } from "./conceptReviewFixtures";
import { conceptOf } from "./interpretationFixtures";
import { deferred } from "./registerEntries";
import { CV } from "./treeFixtures";

const CONFIRMED = CV + "rev_confirmed";
const CONFIRM = "Bestätigen";
const REJECT = "Verwerfen";
const OTHER = "Anderen Eintrag wählen";
const CHOOSE = "Eintrag wählen";
const LINK = "Verknüpfen";
const CANCEL = "Abbrechen";
const UNDO = "Zurücknehmen";
const NONE_FITS = "Kein Eintrag passt";

const BLANK = { template: "<p></p>" };
let shown: VueWrapper | null = null;
let router: Router;
/** The concepts as the server has them: a test changes them as another person would. */
let concepts: Record<string, Concept>;

const named = (id: string, label: string, changes: Partial<Concept> = {}) => conceptRead(id, label, { labels: LABELS, ...changes });
const linked = (id: string, label: string, changes: Partial<Alignment> = {}) =>
  alignmentOf(id, label, { review_status: CONFIRMED, origin: CV + "orig_human", confidence: null, ...changes });
const refusal = (code: string, details: Record<string, unknown> = {}) => new ApiError("server", 409, code, "English.", details);

function signIn(role: Role): void {
  setSession({ id: "0190-r", name: "Konto", roles: [role] });
}

/** The server's side of a decision, as backend app/db/alignment_review.py has it. */
function serve(): void {
  const rejected = new Map<string, { of: string; alignment: Alignment }>();
  vi.spyOn(api, "getConcept").mockImplementation((id) => Promise.resolve(structuredClone(concepts[id])));
  vi.spyOn(api, "getConceptAlignments").mockImplementation((id) =>
    Promise.resolve(structuredClone(conceptWith(id, concepts[id].label, concepts[id].alignments))),
  );
  vi.spyOn(api, "listAlignments").mockImplementation(() =>
    Promise.resolve({ items: [], next: null, relations: [EXACT, CLOSE, BROAD], labels: LABELS }),
  );
  vi.spyOn(api, "getAlignmentRun").mockImplementation(() =>
    Promise.resolve(runOf({ sources: runOf().sources.map((one) => ({ ...one, version: "2026-12-01" })) })),
  );
  vi.spyOn(api, "setAlignment").mockImplementation((id, { system, entry_id, relation, revision }) => {
    const concept = concepts[id];
    if (concept.revision !== revision) return Promise.reject(refusal("stale_revision", { stale: [{ kind: "concept", id, current: concept.revision }] }));
    const own = concept.alignments.find((one) => one.system === system && one.target.iri.endsWith(entry_id));
    if (own) {
      Object.assign(own, { review_status: CONFIRMED, relation, revision: own.revision + 1 });
      return Promise.resolve({ id: own.id, revision: own.revision });
    }
    const made = linked(`new-${entry_id}`, `Eintrag ${entry_id}`, { system, relation });
    concept.alignments = [...concept.alignments, made];
    return Promise.resolve({ id: made.id, revision: 1 });
  });
  vi.spyOn(api, "reviewAlignment").mockImplementation((id, { status, revision, relation }) => {
    const back = rejected.get(id);
    if (back) {
      rejected.delete(id);
      concepts[back.of].alignments.push(back.alignment);
    }
    const concept = Object.values(concepts).find(({ alignments }) => alignments.some((one) => one.id === id));
    const row = concept?.alignments.find((one) => one.id === id);
    if (!concept || !row) return Promise.reject(refusal("stale_revision"));
    Object.assign(row, { review_status: `${CV}rev_${status}`, revision: revision + 1, relation: relation ?? row.relation });
    if (status === "rejected") {
      rejected.set(id, { of: concept.id, alignment: row });
      concept.alignments = concept.alignments.filter((one) => one !== row);
    }
    return Promise.resolve({ id, revision: revision + 1 });
  });
  vi.spyOn(api, "findEntries").mockImplementation(() => Promise.resolve([entryOf("Q900000009", "Gefunden")]));
}

async function open(id = "k1", path = `/konzepte/${id}`): Promise<VueWrapper> {
  await router.push(path);
  shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

/** Searches in the open picker and takes the first entry by keyboard. */
async function pick(part: Pick<VueWrapper, "get">): Promise<void> {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const input = part.get("[role=combobox]");
  await input.setValue("Gefunden");
  await vi.advanceTimersByTimeAsync(300);
  await flushPromises();
  await input.trigger("keydown", { key: "ArrowDown" });
  await input.trigger("keydown", { key: "Enter" });
  await flushPromises();
  vi.useRealTimers();
}

const systems = (wrapper: VueWrapper) => wrapper.findAll("article h3").map((one) => one.text());
/** The rows of a system, by what their headings begin with. */
const rowsOf = (wrapper: VueWrapper, system: string) => items(wrapper).filter((row) => row.get("h3").text().startsWith(system));
const rowOf = (wrapper: VueWrapper, system: string): DOMWrapper<Element> => rowsOf(wrapper, system)[0];
const decided = (wrapper: VueWrapper) => wrapper.get("section[aria-labelledby=alignment-decisions]");
const holdsKeyboard = (row: DOMWrapper<Element>) => row.element.contains(document.activeElement);

/** Has another editor's work read: a decision in the row of another system reads all rows again. */
async function readAgain(wrapper: VueWrapper, system = "GND"): Promise<void> {
  await press(rowOf(wrapper, system), REJECT);
}

/** The page with an entry chosen in the system's row, not linked yet; the GND has a proposal. */
async function chosen(system = "Wikidata"): Promise<VueWrapper> {
  if (system !== "ESCO") concepts.k1.alignments = [...concepts.k1.alignments, alignmentOf("5", "Spannung (GND)", { system: "gnd" })];
  const wrapper = await open();
  const row = rowOf(wrapper, system);
  await press(row, buttonNames(row).includes(CHOOSE) ? CHOOSE : OTHER);
  await pick(wrapper);
  return wrapper;
}

beforeEach(() => {
  vi.restoreAllMocks();
  concepts = { k1: named("k1", "Spannung", { revision: 3 }), k2: named("k2", "Strom") };
  serve();
  signIn("redaktion");
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/konzepte", name: "concepts", component: BLANK },
      { path: "/konzepte/:id", name: "concept", component: ConceptView, props: true },
      { path: "/dokumente/:id", name: "document", component: BLANK },
    ],
  });
});

afterEach(() => {
  vi.useRealTimers();
  shown?.unmount();
  shown = null;
  clearSession();
  document.body.innerHTML = "";
});

describe("the rows of a concept", () => {
  it("offers each system the concept's class has, once", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)")];
    concepts.k2.concept_class = "competency";
    let wrapper = await open();
    expect(systems(wrapper)).toHaveLength(2);
    expect(systems(wrapper)[0]).toContain("Wikidata");
    expect(systems(wrapper)[1]).toBe("GND");
    expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([CONFIRM, REJECT, OTHER]);
    expect(rowOf(wrapper, "GND").text()).toContain(t("conceptPage.notLinked"));

    wrapper.unmount();
    wrapper = await open("k2");
    expect(systems(wrapper)).toEqual(["ESCO"]);
  });

  it("knows the systems of each class as the server does", () => {
    const source = readFileSync(join(process.cwd(), "..", "backend", "app", "db", "alignment_source.py"), "utf8");
    const table = /^ALIGNED:.*?= \{(.*?)^\}/ms.exec(source)?.[1] ?? "";
    const pairs = [...table.matchAll(/"(\w+)": \(([^)]*)\)/g)].flatMap(([, system, classes]) =>
      [...classes.matchAll(/"(\w+)"/g)].map(([, of]) => `${of} ${system}`),
    );
    expect(pairs.length).toBeGreaterThan(2);

    const own = Object.entries(ALIGNED).flatMap(([of, known]) => known.map((system) => `${of} ${system}`));
    // an occupation is no concept: it has no page
    expect(own.sort()).toEqual(pairs.filter((pair) => !pair.startsWith("occupation")).sort());
  });

  it("offers no way to close where nothing was looked up", async () => {
    const wrapper = await open();

    expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([CHOOSE]);
    expect(wrapper.text()).not.toContain(NONE_FITS);
    expect(wrapper.text()).not.toContain(t("alignments.item.open"));
  });

  it("marks an entry the loaded release does not know any more, as the review list does", async () => {
    concepts.k1.alignments = [linked("1", "Spannung (alt)", { target_gone: true }), linked("2", "Spannung (neu)", { system: "gnd", target_gone: false })];
    const wrapper = await open();

    expect(rowOf(wrapper, "Wikidata").text()).toContain(t("alignments.item.gone"));
    expect(rowOf(wrapper, "Wikidata").text()).toContain(t("alignments.item.goneHint"));
    expect(rowOf(wrapper, "GND").text()).not.toContain(t("alignments.item.gone"));
  });

  it("shows what Wikipedia says of an entry, also of one rejected meanwhile while another is chosen", async () => {
    concepts.k1.alignments = [linked("1", "Spannung (Eintrag)"), linked("5", "Spannung (GND)", { system: "gnd" })];
    concepts.k1.introductions = { "1": introductionOf("Spannung") };
    const wrapper = await open();
    expect(rowOf(wrapper, "Wikidata").findAll(".alignment-entry figure")).toHaveLength(1); // under its entry, not below the buttons
    expect(rowOf(wrapper, "Wikidata").findAll("figure")).toHaveLength(1);
    expect(rowOf(wrapper, "GND").find("figure").exists()).toBe(false);

    await press(rowOf(wrapper, "Wikidata"), OTHER);
    concepts.k1.alignments = concepts.k1.alignments.slice(1);
    concepts.k1.introductions = {};
    await readAgain(wrapper);

    expect(rowOf(wrapper, "Wikidata").text()).toContain(t("alignments.item.withdrawn"));
    expect(rowOf(wrapper, "Wikidata").findAll("figure")).toHaveLength(1);
  });

  it("names each row by its system, not by the concept the page is of", async () => {
    concepts.k1.definition = "Erfundene Definition.";
    concepts.k1.alignments = [linked("1", "Spannung (Eintrag)")];
    const wrapper = await open();

    expect(wrapper.findAll("article h3 a")).toEqual([]);
    expect(rowOf(wrapper, "Wikidata").get("h3").text()).toContain("Spannung (Eintrag)");
    expect(wrapper.text().split("Erfundene Definition.")).toHaveLength(2);
  });

  it("reads the concept once, and the relations it may have from the review's first row", async () => {
    await open();

    expect(api.getConcept).toHaveBeenCalledTimes(1);
    expect(vi.mocked(api.listAlignments).mock.calls).toEqual([[{ after: null, limit: 1, system: null }]]);
  });

  it("says of a system that is not loaded that it is not, and by whom it is, and offers no search in it", async () => {
    concepts.k1.alignments = [linked("5", "Spannung (GND)", { system: "gnd" })];
    vi.mocked(api.getAlignmentRun).mockResolvedValue(runOf({ sources: runOf().sources.map((one) => ({ ...one, version: null })) }));
    const wrapper = await open();

    expect(rowOf(wrapper, "Wikidata").text()).toContain("Einträge aus Wikidata lassen sich nicht suchen: Die Daten sind nicht geladen. Das macht der Betreiber.");
    expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([]);
    // what is linked can be rejected all the same
    expect(buttonNames(rowOf(wrapper, "GND"))).toEqual([REJECT]);
  });

  it("offers the search where it is not known whether a system is loaded", async () => {
    vi.mocked(api.getAlignmentRun).mockRejectedValue(new ApiError("server", 503, "service_unavailable"));
    const wrapper = await open();

    expect(items(wrapper).map((row) => buttonNames(row))).toEqual([[CHOOSE], [CHOOSE]]);
  });

  it.each([
    ["a reader who sees an entry of it", "nutzer", [linked("1", "Spannung (Eintrag)", { system: "esco" })], 1],
    ["a reader who sees none", "nutzer", [], 0],
    ["an editor who can search it", "redaktion", [], 1],
  ] as const)("has the sentence ESCO asks for: %s", async (_, role, alignments, times) => {
    signIn(role);
    Object.assign(concepts.k1, { concept_class: "competency", alignments: [...alignments] });
    const wrapper = await open();

    const notices = wrapper.findAll("[lang=en]").filter((one) => one.text() === t("alignments.sources.escoNotice"));
    expect(notices).toHaveLength(times);
  });

  it("has no sentence of ESCO on a content, which has no entry there", async () => {
    expect((await open()).text()).not.toContain(t("alignments.sources.escoNotice"));
  });

  it("shows what is linked where the relations did not come, and offers the rows on another try", async () => {
    concepts.k1.alignments = [linked("1", "Spannung (Eintrag)")];
    vi.mocked(api.listAlignments).mockRejectedValueOnce(new ApiError("server", 503, "service_unavailable"));
    const wrapper = await open();
    expect(items(wrapper)).toHaveLength(0);
    expect(wrapper.get("[data-test=concept-alignments]").text()).toContain("Spannung (Eintrag)");
    expect(wrapper.text()).toContain(t("conceptPage.linkFailed"));

    await press(wrapper, t("states.retry"));

    expect(items(wrapper)).toHaveLength(2);
    expect(document.activeElement?.id).toBe("concept-alignments");
  });

  it("follows the id it is given, the rows of the one before gone at once", async () => {
    const id = ref("k1");
    const scope = effectScope();
    const list = scope.run(() => useConceptAlignments(id));
    await list?.reload();
    const late = deferred<Concept>();
    vi.mocked(api.getConcept).mockImplementationOnce(() => late.promise);

    id.value = "k2";
    await flushPromises();
    expect(list?.items.value).toBeNull();
    late.resolve(concepts.k2);
    await flushPromises();

    expect(list?.items.value?.map(({ concept }) => concept.id)).toEqual(["k2", "k2"]);
    scope.stop();
  });

  describe("read while another reading is under way", () => {
    const row = () => linked("1", "Spannung (alt)", { relation: EXACT });

    it("are those asked for last, whichever answer comes first", async () => {
      const list = useConceptAlignments(ref("k1"));
      const late = deferred<Concept>();
      vi.mocked(api.getConcept).mockImplementationOnce(() => late.promise);
      const first = list.reload();
      concepts.k1.alignments = [row()];
      const second = list.reload();
      await flushPromises();
      late.resolve(named("k1", "Spannung"));

      expect(await Promise.all([first, second])).toEqual([true, true]);
      expect(list.has("1")).toBe(true);
    });

    it("do not bring back a link rejected since it was asked for", async () => {
      concepts.k1.alignments = [row()];
      const list = useConceptAlignments(ref("k1"), () => true);
      await list.reload();
      const late = deferred<Concept>();
      vi.mocked(api.getConcept).mockImplementationOnce(() => late.promise);
      const reading = list.reload();
      const [item] = list.items.value ?? [];
      list.hold({ ...item, alignment: { ...row(), review_status: `${CV}rev_rejected` } });
      late.resolve(structuredClone(concepts.k1));
      await reading;

      expect(list.items.value?.[0].alignment?.review_status).toBe(`${CV}rev_rejected`);
    });
  });
});

describe("a decision on a concept's page", () => {
  it("links a competency nothing was proposed for", async () => {
    concepts.k1.concept_class = "competency";
    const wrapper = await open();
    await press(rowOf(wrapper, "ESCO"), CHOOSE);
    await pick(wrapper);
    await field(rowOf(wrapper, "ESCO"), "Beziehung").setValue(BROAD);
    await press(rowOf(wrapper, "ESCO"), LINK);

    expect(api.findEntries).toHaveBeenCalledWith("esco", "Gefunden", "competency");
    expect(vi.mocked(api.setAlignment).mock.calls).toEqual([["k1", { system: "esco", entry_id: "Q900000009", relation: BROAD, revision: 3 }]]);
    expect(said(wrapper)).toBe("Verknüpft: „Spannung“ mit „Gefunden“.");
    // the row has the link now, and the keyboard is still at it
    expect(items(wrapper)).toHaveLength(1);
    expect(rowOf(wrapper, "ESCO").text()).toContain("Eintrag Q900000009");
    expect(buttonNames(rowOf(wrapper, "ESCO"))).toEqual([REJECT, OTHER]);
    expect(holdsKeyboard(rowOf(wrapper, "ESCO"))).toBe(true);
  });

  it("confirms a proposal, which stays as confirmed, and takes that back", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)")];
    const wrapper = await open();
    await press(rowOf(wrapper, "Wikidata"), CONFIRM);

    expect(vi.mocked(api.reviewAlignment).mock.calls[0]).toEqual(["1", { status: "confirmed", revision: 1, concept: { id: "k1", revision: 3 } }]);
    expect(rowOf(wrapper, "Wikidata").text()).toContain(t("alignments.item.linked"));
    expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([REJECT, OTHER]);
    expect(holdsKeyboard(rowOf(wrapper, "Wikidata"))).toBe(true);

    await press(decided(wrapper), UNDO);
    expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([CONFIRM, REJECT, OTHER]);
    expect(holdsKeyboard(rowOf(wrapper, "Wikidata"))).toBe(true);
  });

  it("rejects a link, whose system is offered anew, and brings it back", async () => {
    concepts.k1.alignments = [linked("1", "Spannung (Eintrag)")];
    const wrapper = await open();
    await press(rowOf(wrapper, "Wikidata"), REJECT);
    expect(systems(wrapper)).toEqual(["Wikidata", "GND"]);
    expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([CHOOSE]);
    expect(holdsKeyboard(rowOf(wrapper, "Wikidata"))).toBe(true);

    await press(wrapper.get(".concept-said"), UNDO);
    expect(rowOf(wrapper, "Wikidata").text()).toContain("Spannung (Eintrag)");
    expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([REJECT, OTHER]);
  });

  it("is not offered again before the row is read as it now stands", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)")];
    const wrapper = await open();
    const late = deferred<Concept>();
    vi.mocked(api.getConcept).mockImplementationOnce(() => late.promise);
    await press(rowOf(wrapper, "Wikidata"), CONFIRM);

    expect(button(rowOf(wrapper, "Wikidata"), CONFIRM).attributes("aria-disabled")).toBe("true");
    late.resolve(structuredClone(concepts.k1));
    await flushPromises();
    expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([REJECT, OTHER]);
  });

  it("replaces an exact link by another, one row for the system all the while", async () => {
    concepts.k1.alignments = [linked("1", "Spannung (alt)", { relation: EXACT })];
    const wrapper = await open();
    await press(rowOf(wrapper, "Wikidata"), OTHER);
    await pick(wrapper);
    await field(rowOf(wrapper, "Wikidata"), "Beziehung").setValue(EXACT);
    vi.mocked(api.setAlignment).mockRejectedValueOnce(refusal("no_such_target"));
    await press(rowOf(wrapper, "Wikidata"), LINK);

    // the old one went first and the new one was refused: the row stays, with the entry chosen
    expect(systems(wrapper)).toHaveLength(2);
    expect(rowOf(wrapper, "Wikidata").text()).toContain(t("alignments.item.rejected"));
    await press(rowOf(wrapper, "Wikidata"), LINK);

    expect(systems(wrapper)).toHaveLength(2);
    expect(rowOf(wrapper, "Wikidata").text()).toContain("Eintrag Q900000009");
    expect(wrapper.text()).not.toContain(t("alignments.item.rejected"));
  });

  it.each([
    ["linked, which it stays", linked("1", "Spannung (alt)"), new ApiError("server", 429, "rate_limited")],
    ["proposed, which another confirmed meanwhile", alignmentOf("1", "Spannung (alt)"), refusal("stale_revision")],
  ])("does not say that the entry replaced waits for a decision where it could not be rejected: %s", async (_, before, error) => {
    concepts.k1.alignments = [before];
    const wrapper = await open();
    await press(rowOf(wrapper, "Wikidata"), OTHER);
    await pick(wrapper);
    vi.mocked(api.reviewAlignment).mockImplementationOnce(() => {
      concepts.k1.alignments[0].review_status = CONFIRMED;
      return Promise.reject(error);
    });
    await press(rowOf(wrapper, "Wikidata"), LINK);

    expect(said(wrapper)).toBe("Verknüpft, aber nichts verworfen: „Spannung“ ist mit „Gefunden“ verknüpft. „Spannung (alt)“ ließ sich nicht verwerfen und steht weiter daneben.");
    expect(rowsOf(wrapper, "Wikidata").map((row) => buttonNames(row))).toEqual([
      [REJECT, OTHER],
      [REJECT, OTHER],
    ]);
  });

  describe("on an entry in place of another, which is told as it was read after", () => {
    const LINKED = "Verknüpft: „Spannung“ mit „Gefunden“.";
    const NOT_ALL = "Verknüpft, aber nichts verworfen: „Spannung“ ist mit „Gefunden“ verknüpft.";
    const UNSURE = "Verknüpft, aber vielleicht nichts verworfen: „Spannung“ ist mit „Gefunden“ verknüpft.";
    const lost = new ApiError("network", 0);

    /** Another entry linked in place of a proposal; `rejection` is what its rejection comes to. */
    async function replace(rejection: () => Promise<never>): Promise<VueWrapper> {
      concepts.k1.alignments = [alignmentOf("1", "Spannung (alt)")];
      const wrapper = await open();
      await press(rowOf(wrapper, "Wikidata"), OTHER);
      await pick(wrapper);
      vi.mocked(api.reviewAlignment).mockImplementationOnce(rejection);
      await press(rowOf(wrapper, "Wikidata"), LINK);
      return wrapper;
    }
    const withoutOld = () => (concepts.k1.alignments = concepts.k1.alignments.filter(({ id }) => id !== "1"));

    it.each([
      ["another rejected it meanwhile", refusal("stale_revision")],
      ["it was rejected, and the answer was lost", lost],
    ])("%s: it is gone, and its row with it", async (_, error) => {
      vi.mocked(api.getConceptAlignments).mockRejectedValue(lost);
      const wrapper = await replace(() => {
        withoutOld();
        return Promise.reject(error);
      });

      expect(said(wrapper)).toBe(`${LINKED} „Spannung (alt)“ steht nicht mehr daneben.`);
      expect(rowsOf(wrapper, "Wikidata")).toHaveLength(1);
      expect(rowOf(wrapper, "Wikidata").text()).toContain("Eintrag Q900000009");
      expect(holdsKeyboard(rowOf(wrapper, "Wikidata"))).toBe(true);
    });

    it("the role went meanwhile: what a reader is not told of is not called gone", async () => {
      const wrapper = await replace(() => {
        withoutOld(); // as the server answers a reader
        return Promise.reject(new ApiError("server", 403, "not_editor"));
      });

      expect(said(wrapper)).toBe(`${NOT_ALL} „Spannung (alt)“ ließ sich nicht verwerfen.`);
      expect(wrapper.text()).not.toContain(t("alignments.item.withdrawn"));
    });

    it("no answer came, and it is a proposal still: it waits", async () => {
      vi.mocked(api.getConceptAlignments).mockRejectedValue(lost);
      const wrapper = await replace(() => Promise.reject(lost));

      expect(said(wrapper)).toBe(`${NOT_ALL} „Spannung (alt)“ ließ sich nicht verwerfen und wartet weiter auf deine Entscheidung.`);
    });

    it.each([
      ["no answer came", lost, `${UNSURE} Ob „Spannung (alt)“ verworfen ist, ist nicht bekannt: Es kam keine Antwort.`],
      ["it was refused", new ApiError("server", 429, "rate_limited"), `${NOT_ALL} „Spannung (alt)“ ließ sich nicht verwerfen.`],
    ])("%s, nor a reading after it: nothing is concluded", async (_, error, words) => {
      vi.mocked(api.getConceptAlignments).mockRejectedValue(lost);
      const wrapper = await replace(() => {
        vi.mocked(api.getConcept).mockRejectedValue(lost);
        return Promise.reject(error);
      });

      expect(said(wrapper)).toBe(words);
    });
  });

  it("on a proposal that is there no more says so, and calls it rejected by nobody", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)")];
    const wrapper = await open();
    concepts.k1.alignments = [];
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(new ApiError("server", 404, "no_alignment"));
    await press(rowOf(wrapper, "Wikidata"), CONFIRM);

    expect(said(wrapper)).toContain("Nicht mehr so in der Liste: „Spannung“");
    expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([CHOOSE]);
    expect(rowOf(wrapper, "Wikidata").text().toLowerCase()).not.toContain("verworfen");
  });

  describe("on the relation of a link", () => {
    const relationSent = (relation: string, revision: number) => ["0009", { status: "confirmed", revision, concept: { id: "k1", revision: 3 }, relation }];

    /** The link's own entry chosen again, with another relation or the one it has. */
    async function choose(relation: string): Promise<VueWrapper> {
      concepts.k1.alignments = [linked("0009", "Gefunden", { relation: BROAD, revision: 4 }), alignmentOf("5", "Spannung (GND)", { system: "gnd" })];
      const wrapper = await open();
      await press(rowOf(wrapper, "Wikidata"), OTHER);
      await pick(wrapper);
      await field(rowOf(wrapper, "Wikidata"), "Beziehung").setValue(relation);
      return wrapper;
    }

    it("is sent at the revision shown, and taken back to the relation it had, the link confirmed as before", async () => {
      const wrapper = await choose(EXACT);
      await press(rowOf(wrapper, "Wikidata"), LINK);
      expect(rowOf(wrapper, "Wikidata").text()).toContain(LABELS[EXACT]);

      await press(decided(wrapper), UNDO);

      expect(api.setAlignment).not.toHaveBeenCalled();
      expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([relationSent(EXACT, 4), relationSent(BROAD, 5)]);
      expect(said(wrapper)).toBe("Zurückgenommen: „Spannung“ ist wieder so mit „Gefunden“ verknüpft wie zuvor.");
      expect(rowOf(wrapper, "Wikidata").text()).toContain(LABELS[BROAD]);
      expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([REJECT, OTHER]);
    });

    it("does not go over what another made of it meanwhile, and is taken back to that once it was seen", async () => {
      const wrapper = await choose(EXACT);
      Object.assign(concepts.k1.alignments[0], { relation: CLOSE, revision: 5 });
      vi.mocked(api.reviewAlignment).mockRejectedValueOnce(refusal("stale_revision"));
      await press(rowOf(wrapper, "Wikidata"), LINK);
      expect(rowOf(wrapper, "Wikidata").get("[role=alert]").text()).toContain(t("conceptReview.failed.meanwhile"));
      expect(rowOf(wrapper, "Wikidata").text()).toContain(LABELS[CLOSE]);
      expect(concepts.k1.alignments[0].relation).toBe(CLOSE);

      await press(rowOf(wrapper, "Wikidata"), LINK);
      await press(decided(wrapper), UNDO);
      expect(vi.mocked(api.reviewAlignment).mock.calls.slice(1)).toEqual([relationSent(EXACT, 5), relationSent(CLOSE, 6)]);
    });

    it("never confirms again by the way back what another rejected meanwhile", async () => {
      const wrapper = await choose(EXACT);
      const [gone] = concepts.k1.alignments;
      concepts.k1.alignments = concepts.k1.alignments.slice(1);
      vi.mocked(api.reviewAlignment).mockRejectedValueOnce(refusal("stale_revision"));
      await press(rowOf(wrapper, "Wikidata"), LINK);
      expect(rowOf(wrapper, "Wikidata").text()).toContain(t("alignments.item.withdrawn"));
      expect(api.setAlignment).not.toHaveBeenCalled();

      // the reader links it all the same, having seen that
      vi.mocked(api.setAlignment).mockImplementationOnce(() => {
        concepts.k1.alignments.unshift({ ...gone, relation: EXACT, revision: 6 });
        return Promise.resolve({ id: "0009", revision: 6 });
      });
      await press(rowOf(wrapper, "Wikidata"), LINK);
      await press(decided(wrapper), UNDO);
      expect(vi.mocked(api.reviewAlignment).mock.lastCall).toEqual(["0009", { status: "proposed", revision: 6 }]);
      expect(said(wrapper)).toContain("„Gefunden“ ist jetzt ein Vorschlag.");
    });

    it("left as it was has nothing to take back", async () => {
      const wrapper = await choose(BROAD);
      vi.mocked(api.setAlignment).mockResolvedValueOnce({ id: "0009", revision: 4 });
      await press(rowOf(wrapper, "Wikidata"), LINK);

      expect(said(wrapper)).toBe("Verknüpft: „Spannung“ mit „Gefunden“.");
      expect(buttonNames(decided(wrapper))).toEqual([]);
    });

    it("left as it was, but over another's rejection nobody saw here: is taken back to a proposal, not confirmed", async () => {
      const wrapper = await choose(BROAD);
      vi.mocked(api.setAlignment).mockResolvedValueOnce({ id: "0009", revision: 6 });
      await press(rowOf(wrapper, "Wikidata"), LINK);
      await press(decided(wrapper), UNDO);

      expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([["0009", { status: "proposed", revision: 6 }]]);
      expect(said(wrapper)).toContain("„Gefunden“ ist jetzt ein Vorschlag.");
    });

    it("without an answer is looked up, then on the reader's word, and the form closes once it is found saved", async () => {
      const wrapper = await choose(EXACT);
      vi.mocked(api.getConceptAlignments).mockRejectedValueOnce(new ApiError("network", 0));
      vi.mocked(api.reviewAlignment).mockImplementationOnce(() => {
        Object.assign(concepts.k1.alignments[0], { relation: EXACT, revision: 5 });
        return Promise.reject(new ApiError("network", 0));
      });
      await press(rowOf(wrapper, "Wikidata"), LINK);
      await press(rowOf(wrapper, "Wikidata"), t("conceptReview.failed.lookAgain"));

      expect(api.reviewAlignment).toHaveBeenCalledTimes(1);
      expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([REJECT, OTHER]);
      await press(decided(wrapper), UNDO);
      expect(vi.mocked(api.reviewAlignment).mock.lastCall).toEqual(relationSent(BROAD, 5));
    });

    it("sent again after the rows were read claims no way back to what was", async () => {
      const wrapper = await choose(EXACT);
      vi.mocked(api.getConceptAlignments).mockRejectedValueOnce(new ApiError("network", 0));
      vi.mocked(api.reviewAlignment).mockImplementationOnce(() => {
        Object.assign(concepts.k1.alignments[0], { relation: EXACT, revision: 5 });
        return Promise.reject(new ApiError("network", 0));
      });
      await press(rowOf(wrapper, "Wikidata"), LINK);
      await readAgain(wrapper);
      vi.mocked(api.setAlignment).mockResolvedValueOnce({ id: "0009", revision: 5 });
      await press(rowOf(wrapper, "Wikidata"), LINK);

      const own = decided(wrapper).findAll("ol > li").filter((one) => one.text().includes("Gefunden"));
      expect(own.map((one) => buttonNames(one))).toEqual([[]]);
    });

    it("in place of another exact link whose rejection had no answer: is sent once that is found", async () => {
      concepts.k1.alignments = [linked("1", "Spannung (alt)", { relation: EXACT }), linked("0009", "Gefunden", { relation: BROAD, revision: 4 })];
      const wrapper = await open();
      await press(rowsOf(wrapper, "Wikidata")[0], OTHER);
      await pick(wrapper);
      await field(rowsOf(wrapper, "Wikidata")[0], "Beziehung").setValue(EXACT);
      vi.mocked(api.reviewAlignment).mockImplementationOnce(() => {
        concepts.k1.alignments = concepts.k1.alignments.slice(1);
        return Promise.reject(new ApiError("network", 0));
      });
      vi.mocked(api.getConceptAlignments).mockRejectedValueOnce(new ApiError("network", 0));
      await press(rowsOf(wrapper, "Wikidata")[0], LINK);
      await press(rowsOf(wrapper, "Wikidata")[0], t("conceptReview.failed.lookAgain"));

      expect(vi.mocked(api.reviewAlignment).mock.calls.slice(1)).toEqual([relationSent(EXACT, 4)]);
      expect(said(wrapper)).toBe("Ersetzt: „Spannung“ ist jetzt mit „Gefunden“ verknüpft, „Spannung (alt)“ ist verworfen.");
    });

    it("in place of another exact link, without an answer: does not say that nothing is linked, nor rejects twice", async () => {
      concepts.k1.alignments = [linked("1", "Spannung (alt)", { relation: EXACT }), linked("0009", "Gefunden", { relation: BROAD, revision: 4 })];
      const wrapper = await open();
      await press(rowsOf(wrapper, "Wikidata")[0], OTHER);
      await pick(wrapper);
      await field(rowsOf(wrapper, "Wikidata")[0], "Beziehung").setValue(EXACT);
      const answers = vi.mocked(api.reviewAlignment).getMockImplementation();
      vi.mocked(api.reviewAlignment).mockImplementation((id, verdict) => {
        const answer = answers?.(id, verdict) ?? Promise.reject(new Error("no server"));
        return id === "0009" ? answer.then(() => Promise.reject(new ApiError("network", 0))) : answer;
      });
      vi.mocked(api.getConceptAlignments).mockRejectedValueOnce(new ApiError("network", 0));
      await press(rowsOf(wrapper, "Wikidata")[0], LINK);
      expect(said(wrapper)).toBe("Verworfen: „Spannung (alt)“ für „Spannung“.");

      await press(rowsOf(wrapper, "Wikidata")[0], t("conceptReview.failed.lookAgain"));
      expect(said(wrapper)).toBe("Ersetzt: „Spannung“ ist jetzt mit „Gefunden“ verknüpft, „Spannung (alt)“ ist verworfen.");
      expect(decided(wrapper).findAll("ol > li")).toHaveLength(2);
      expect(rowsOf(wrapper, "Wikidata")).toHaveLength(1);
    });
  });

  describe("overtaken by a later one of one's own", () => {
    const entries = (wrapper: VueWrapper) => decided(wrapper).findAll("ol > li");

    it("is offered to be taken back no more, and says why", async () => {
      const wrapper = await chosen();
      await press(rowOf(wrapper, "Wikidata"), LINK);
      await press(rowOf(wrapper, "Wikidata"), REJECT);

      expect(entries(wrapper).map((one) => buttonNames(one))).toEqual([[UNDO], []]);
      expect(words(entries(wrapper)[1])).toContain("durch eine spätere Entscheidung von dir überholt");

      // another entry's decision is another matter, and what was taken back stays told as that
      await press(entries(wrapper)[0], UNDO);
      await press(rowOf(wrapper, "Wikidata"), REJECT);
      expect(words(entries(wrapper)[1])).toContain("zurückgenommen");
      expect(words(entries(wrapper)[1])).not.toContain("überholt");
    });

    it("leaves the way back of a decision on another entry", async () => {
      concepts.k1.alignments = [alignmentOf("1", "Spannung (alt)"), alignmentOf("5", "Spannung (GND)", { system: "gnd" })];
      const wrapper = await open();
      await press(rowOf(wrapper, "GND"), CONFIRM);
      await press(rowOf(wrapper, "Wikidata"), CONFIRM);

      expect(entries(wrapper).map((one) => buttonNames(one))).toEqual([[UNDO], [UNDO]]);
    });
  });

  describe("on the relation of a confirmed link alone", () => {
    const SAVE = "Beziehung speichern";
    const sent = (relation: string, revision: number) => ["7", { status: "confirmed", revision, concept: { id: "k1", revision: 3 }, relation }];

    async function related(relation: string): Promise<VueWrapper> {
      concepts.k1.alignments = [linked("7", "Spannung (Eintrag)", { relation: BROAD, revision: 4 }), alignmentOf("5", "Spannung (GND)", { system: "gnd" })];
      const wrapper = await open();
      await field(rowOf(wrapper, "Wikidata"), "Beziehung").setValue(relation);
      return wrapper;
    }

    it("is saved from its row, told with the relation, and taken back", async () => {
      const wrapper = await related(EXACT);
      await press(rowOf(wrapper, "Wikidata"), SAVE);

      expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([sent(EXACT, 4)]);
      expect(said(wrapper)).toBe("Beziehung geändert: „Spannung“ bleibt mit „Spannung (Eintrag)“ verknüpft.");
      expect(words(decided(wrapper))).toContain("Beziehung geändert zu: gleichwertig");
      expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([REJECT, OTHER]);
      expect(holdsKeyboard(rowOf(wrapper, "Wikidata"))).toBe(true);

      await press(decided(wrapper), UNDO);
      expect(vi.mocked(api.reviewAlignment).mock.lastCall).toEqual(sent(BROAD, 5));
      expect(field(rowOf(wrapper, "Wikidata"), "Beziehung").element.value).toBe(BROAD);
      expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([REJECT, OTHER]);
    });

    it("tells two changes apart, the last alone to be taken back", async () => {
      const wrapper = await related(EXACT);
      await press(rowOf(wrapper, "Wikidata"), SAVE);
      await field(rowOf(wrapper, "Wikidata"), "Beziehung").setValue(CLOSE);
      await press(rowOf(wrapper, "Wikidata"), SAVE);

      const entries = decided(wrapper).findAll("ol > li");
      expect(entries.map((one) => /Beziehung geändert zu: ([^)–]*?)\s*(–|Zurück)/.exec(words(one))?.[1])).toEqual(["nahezu gleichwertig", "gleichwertig"]);
      expect(entries.map((one) => buttonNames(one))).toEqual([[UNDO], []]);
    });

    it("has no button until another is chosen, and is asked about before the page is left", async () => {
      const wrapper = await related(EXACT);
      void router.push("/konzepte");
      await flushPromises();
      expect(wrapper.get("[role=dialog]").text()).toContain(t("alignments.leave.chosen"));
      await press(wrapper.get("[role=dialog]"), t("conceptReview.leave.cancel"));

      await field(rowOf(wrapper, "Wikidata"), "Beziehung").setValue(BROAD);
      expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([REJECT, OTHER]);
      void router.push("/konzepte");
      await flushPromises();
      expect(router.currentRoute.value.path).toBe("/konzepte");
    });

    it("refused keeps what was chosen, and does not go over another's change", async () => {
      const wrapper = await related(EXACT);
      Object.assign(concepts.k1.alignments[0], { relation: CLOSE, revision: 5 });
      vi.mocked(api.reviewAlignment).mockRejectedValueOnce(refusal("stale_revision"));
      await press(rowOf(wrapper, "Wikidata"), SAVE);

      expect(rowOf(wrapper, "Wikidata").get("[role=alert]").text()).toContain(t("conceptReview.failed.meanwhile"));
      expect(field(rowOf(wrapper, "Wikidata"), "Beziehung").element.value).toBe(EXACT);
      await press(rowOf(wrapper, "Wikidata"), SAVE);
      expect(vi.mocked(api.reviewAlignment).mock.lastCall).toEqual(sent(EXACT, 5));
    });

    it("without an answer is looked up on the reader's word, and nothing stays chosen once it is found saved", async () => {
      const wrapper = await related(EXACT);
      vi.mocked(api.getConceptAlignments).mockRejectedValueOnce(new ApiError("network", 0));
      vi.mocked(api.reviewAlignment).mockImplementationOnce(() => {
        Object.assign(concepts.k1.alignments[0], { relation: EXACT, revision: 5 });
        return Promise.reject(new ApiError("network", 0));
      });
      await press(rowOf(wrapper, "Wikidata"), SAVE);
      await press(rowOf(wrapper, "Wikidata"), t("conceptReview.failed.lookAgain"));

      expect(api.reviewAlignment).toHaveBeenCalledTimes(1);
      await press(decided(wrapper), UNDO);
      expect(field(rowOf(wrapper, "Wikidata"), "Beziehung").element.value).toBe(BROAD);
    });

    it("is a reader's to read alone", async () => {
      signIn("nutzer");
      concepts.k1.alignments = [linked("7", "Spannung (Eintrag)", { relation: BROAD })];
      const wrapper = await open();

      expect(wrapper.find("select").exists()).toBe(false);
      expect(wrapper.text()).toContain(LABELS[BROAD]);
    });
  });

  describe("shows what tells one entry from another", () => {
    it("the id, linked and chosen, and before linking that it only lists what a word may mean", async () => {
      vi.mocked(api.findEntries).mockResolvedValue([entryOf("Q900000009", "Gefunden", { ambiguous: true })]);
      const wrapper = await chosen();
      const row = rowOf(wrapper, "Wikidata");
      expect(row.text()).toContain("Wikidata Q900000009, Fassung");
      expect(row.text()).toContain(t("alignments.picker.ambiguous"));

      await press(row, LINK);
      expect(rowOf(wrapper, "Wikidata").text()).not.toContain(t("alignments.picker.ambiguous"));
    });

    it("the code of an ESCO entry where it has one, not its address", async () => {
      concepts.k1.concept_class = "competency";
      vi.mocked(api.findEntries).mockResolvedValue([entryOf("http://data.europa.eu/esco/skill/9", "Gefunden", { code: "S1.2" })]);
      const wrapper = await chosen("ESCO");
      expect(rowOf(wrapper, "ESCO").text()).toContain("ESCO S1.2, Fassung");
      expect(rowOf(wrapper, "ESCO").text()).not.toContain("data.europa.eu");
    });
  });

  it("on an entry that was proposed, chosen by hand, is taken back to a proposal", async () => {
    concepts.k1.alignments = [alignmentOf("0009", "Gefunden")];
    const wrapper = await open();
    await press(rowOf(wrapper, "Wikidata"), OTHER);
    await pick(wrapper);
    await press(rowOf(wrapper, "Wikidata"), LINK);
    await press(decided(wrapper), UNDO);

    expect(vi.mocked(api.reviewAlignment).mock.calls).toEqual([["0009", { status: "proposed", revision: 2 }]]);
    expect(said(wrapper)).toContain("„Gefunden“ ist jetzt ein Vorschlag.");
  });

  describe("being taken back", () => {
    const unloaded = () => {
      const unload = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(unload);
      return unload.defaultPrevented;
    };

    async function rejected(): Promise<VueWrapper> {
      concepts.k1.alignments = [linked("1", "Spannung (Eintrag)")];
      const wrapper = await open();
      await press(rowOf(wrapper, "Wikidata"), REJECT);
      expect(unloaded()).toBe(false);
      return wrapper;
    }

    it("is asked about before the page is left, and puts no keyboard on the next page once it is", async () => {
      const wrapper = await rejected();
      const late = deferred<{ id: string; revision: number }>();
      vi.mocked(api.reviewAlignment).mockImplementationOnce(() => late.promise);
      await press(decided(wrapper), UNDO);
      expect(unloaded()).toBe(true);
      void router.push("/konzepte/k2");
      await flushPromises();
      expect(wrapper.get("[role=dialog]").text()).toContain(t("alignments.leave.sending"));
      await press(wrapper.get("[role=dialog]"), t("conceptReview.leave.anyway"));

      // the next concept's page has a decision of its own
      await press(rowOf(wrapper, "Wikidata"), CHOOSE);
      await pick(wrapper);
      await press(rowOf(wrapper, "Wikidata"), LINK);
      (document.activeElement as HTMLElement).blur();
      late.resolve({ id: "1", revision: 3 });
      await flushPromises();
      expect(document.activeElement).toBe(document.body);
    });

    it("is asked about while it is not known whether that was saved", async () => {
      const wrapper = await rejected();
      vi.mocked(api.reviewAlignment).mockRejectedValueOnce(new ApiError("network", 0));
      vi.mocked(api.getConceptAlignments).mockRejectedValueOnce(new ApiError("network", 0));
      await press(decided(wrapper), UNDO);

      expect(unloaded()).toBe(true);
      void router.push("/konzepte/k2");
      await flushPromises();
      expect(wrapper.get("[role=dialog]").text()).toContain(t("alignments.leave.unknown"));
    });
  });

  it("without an answer looks what became of it before it says anything", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)")];
    const wrapper = await open();
    vi.mocked(api.reviewAlignment).mockImplementationOnce(() => {
      Object.assign(concepts.k1.alignments[0], { review_status: CONFIRMED, revision: 2 });
      return Promise.reject(new ApiError("network", 0));
    });
    await press(rowOf(wrapper, "Wikidata"), CONFIRM);

    expect(said(wrapper)).toBe("Verknüpft: „Spannung“ mit „Spannung (Eintrag)“.");
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
  });

  it("refused for another exact link leads to that one, which can be rejected there", async () => {
    const wrapper = await open();
    await press(rowOf(wrapper, "Wikidata"), CHOOSE);
    await pick(wrapper);
    // another editor linked it meanwhile
    concepts.k1.alignments = [linked("7", "Spannung (fremd)", { relation: EXACT })];
    vi.mocked(api.setAlignment).mockRejectedValueOnce(refusal("exact_match_exists", { alignment_id: "7", concept_id: "k1" }));
    await press(rowOf(wrapper, "Wikidata"), LINK);
    expect(wrapper.get("[data-test=alignment-rival]").text()).toContain("Spannung (fremd)");

    await press(wrapper.get("[data-test=alignment-rival]"), t("alignments.rival.reject"));
    expect(button(rowOf(wrapper, "Wikidata"), LINK).element).toBe(document.activeElement);
    await press(rowOf(wrapper, "Wikidata"), LINK);

    expect(systems(wrapper)).toHaveLength(2);
    expect(rowOf(wrapper, "Wikidata").text()).toContain("Eintrag Q900000009");
  });

  it("goes on, the other entry shown too, where the server is older than the page and tells of no introductions", async () => {
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve({ ...structuredClone(concepts[id]), introductions: undefined }));
    vi.mocked(api.getConceptAlignments).mockImplementation((id) =>
      Promise.resolve({ ...conceptWith(id, concepts[id].label, concepts[id].alignments), introductions: undefined }),
    );
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)"), linked("7", "Spannung (fremd)", { system: "gnd", relation: EXACT })];
    const wrapper = await open();
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(refusal("exact_match_exists", { alignment_id: "7", concept_id: "k1" }));
    await press(rowOf(wrapper, "Wikidata"), CONFIRM);

    expect(wrapper.get("[data-test=alignment-rival]").text()).toContain("Spannung (fremd)");
    expect(wrapper.find("figure").exists()).toBe(false);
  });

  it("refused for the role ends the editing, and says why", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)")];
    const wrapper = await open();
    vi.mocked(api.reviewAlignment).mockRejectedValueOnce(new ApiError("server", 403, "not_editor"));
    await press(rowOf(wrapper, "Wikidata"), CONFIRM);

    expect(rowOf(wrapper, "Wikidata").get("[role=alert]").text()).toContain(refusalText("not_editor"));
    expect(items(wrapper).flatMap((row) => buttonNames(row))).toEqual([]);
  });
});

describe("an entry chosen and not saved", () => {
  /** An entry chosen for Wikidata, beside a proposal of the GND to decide on. */
  it("keeps the entry chosen when the concept was renamed meanwhile, and says so", async () => {
    const wrapper = await chosen();
    Object.assign(concepts.k1, { label: "Elektrische Spannung", revision: 4 });
    await press(rowOf(wrapper, "Wikidata"), LINK);

    expect(rowOf(wrapper, "Wikidata").get("[role=alert]").text()).toContain(t("conceptReview.failed.meanwhile"));
    expect(rowOf(wrapper, "Wikidata").text()).toContain("Gefunden");
    expect(wrapper.get("h1").text()).toBe("Elektrische Spannung");

    await press(rowOf(wrapper, "Wikidata"), LINK);
    expect(vi.mocked(api.setAlignment).mock.lastCall?.[1].revision).toBe(4);
    expect(said(wrapper)).toBe("Verknüpft: „Elektrische Spannung“ mit „Gefunden“.");
  });

  it("stays when the rows are read again and its system was linked by another, whose link stands beside", async () => {
    const wrapper = await chosen();
    concepts.k1.alignments.push(linked("7", "Spannung (fremd)"));
    await readAgain(wrapper);

    expect(rowsOf(wrapper, "Wikidata")).toHaveLength(2);
    expect(words(rowsOf(wrapper, "Wikidata")[0])).toContain("Gefunden");
    expect(rowsOf(wrapper, "Wikidata")[1].text()).toContain("Spannung (fremd)");

    // let go, the row says nothing that is not so
    await press(rowsOf(wrapper, "Wikidata")[0], CANCEL);
    expect(rowsOf(wrapper, "Wikidata")).toHaveLength(1);
    expect(rowOf(wrapper, "Wikidata").text()).toContain("Spannung (fremd)");
    expect(holdsKeyboard(rowOf(wrapper, "Wikidata"))).toBe(true);
  });

  it("stays when the proposal it was to replace is there no more, which is said at the row", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)")];
    const wrapper = await chosen();
    concepts.k1.alignments = concepts.k1.alignments.filter(({ id }) => id !== "1");
    await readAgain(wrapper);

    expect(rowsOf(wrapper, "Wikidata")).toHaveLength(1);
    // by whom it went, a person or a run, the page does not know
    expect(rowOf(wrapper, "Wikidata").text()).toContain(t("alignments.item.withdrawn"));
    expect(rowOf(wrapper, "Wikidata").text().toLowerCase()).not.toContain("verworfen");
    expect(rowOf(wrapper, "Wikidata").text()).not.toContain(t("alignments.item.machine"));
    vi.mocked(api.reviewAlignment).mockClear();
    await press(rowOf(wrapper, "Wikidata"), LINK);

    // nothing is left to reject
    expect(api.reviewAlignment).not.toHaveBeenCalled();
    expect(said(wrapper)).toBe("Verknüpft: „Spannung“ mit „Gefunden“.");
    expect(rowsOf(wrapper, "Wikidata")).toHaveLength(1);
    expect(rowOf(wrapper, "Wikidata").text()).toContain("Eintrag Q900000009");
  });

  it("let go, leaves no row of an entry that is there no more: its system is offered anew", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)")];
    const wrapper = await chosen();
    concepts.k1.alignments = concepts.k1.alignments.filter(({ id }) => id !== "1");
    await readAgain(wrapper);
    await press(rowOf(wrapper, "Wikidata"), CANCEL);

    expect(rowsOf(wrapper, "Wikidata").map((row) => buttonNames(row))).toEqual([[CHOOSE]]);
    expect(holdsKeyboard(rowOf(wrapper, "Wikidata"))).toBe(true);
  });

  it("a relation alone, of an entry that is there no more, goes, but the row says why", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)"), alignmentOf("5", "Spannung (GND)", { system: "gnd" })];
    const wrapper = await open();
    await field(rowOf(wrapper, "Wikidata"), "Beziehung").setValue(EXACT);
    concepts.k1.alignments = concepts.k1.alignments.filter(({ id }) => id !== "1");
    await readAgain(wrapper);

    expect(rowOf(wrapper, "Wikidata").text()).toContain(t("alignments.item.withdrawn"));
    expect(buttonNames(rowOf(wrapper, "Wikidata"))).toEqual([OTHER]);
  });

  it("stays in its place among the entries of its system, and the keyboard with it", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Erster)"), alignmentOf("2", "Spannung (Zweiter)")];
    const wrapper = await open();
    await press(rowsOf(wrapper, "Wikidata")[1], OTHER);
    await pick(wrapper);
    concepts.k1.alignments = concepts.k1.alignments.filter(({ id }) => id !== "2");
    concepts.k1.revision = 4;
    await press(rowsOf(wrapper, "Wikidata")[1], LINK);

    expect(rowsOf(wrapper, "Wikidata").map((row) => row.text().includes("Gefunden"))).toEqual([false, true]);
    expect(holdsKeyboard(rowsOf(wrapper, "Wikidata")[1])).toBe(true);
  });

  it("refused for the role keeps its row, beside another's link too, and the reason in it", async () => {
    const wrapper = await chosen();
    concepts.k1.alignments.push(linked("7", "Spannung (fremd)"));
    await readAgain(wrapper);
    vi.mocked(api.setAlignment).mockRejectedValueOnce(new ApiError("server", 403, "not_editor"));
    await press(rowsOf(wrapper, "Wikidata")[0], LINK);

    expect(rowsOf(wrapper, "Wikidata")[0].get("[role=alert]").text()).toContain(refusalText("not_editor"));
  });

  it("made anew in a row whose link could not be read, stays at the next reading", async () => {
    const wrapper = await chosen();
    vi.mocked(api.getConcept).mockRejectedValue(new ApiError("network", 0));
    await press(rowOf(wrapper, "Wikidata"), LINK);
    expect(wrapper.text()).toContain(t("conceptPage.reloadFailed"));
    await press(rowOf(wrapper, "Wikidata"), CHOOSE);
    await pick(wrapper);
    vi.mocked(api.getConcept).mockImplementation((id) => Promise.resolve(structuredClone(concepts[id])));
    await press(wrapper, t("states.retry"));

    expect(rowsOf(wrapper, "Wikidata")).toHaveLength(2);
    expect(rowsOf(wrapper, "Wikidata")[0].text()).toContain("Gefunden");
    expect(buttonNames(rowsOf(wrapper, "Wikidata")[0])).toContain(LINK);
  });

  it("stays when the rows did not come, and says that they may be old", async () => {
    const wrapper = await chosen();
    vi.mocked(api.getConcept).mockRejectedValue(new ApiError("server", 503, "service_unavailable"));
    await readAgain(wrapper);

    expect(rowOf(wrapper, "Wikidata").text()).toContain("Gefunden");
    expect(wrapper.text()).toContain(t("conceptPage.reloadFailed"));
  });

  it("goes with the concept where that was merged meanwhile: that is said, and the page leads to today's", async () => {
    const wrapper = await chosen();
    Object.assign(concepts.k1, { state: "merged", merged_into: conceptOf("k2", "Strom", { state: "confirmed" }) });
    vi.mocked(api.setAlignment).mockRejectedValueOnce(refusal("concept_not_confirmed"));
    await press(rowOf(wrapper, "Wikidata"), LINK);

    expect(items(wrapper)).toHaveLength(0);
    expect(wrapper.get("[data-test=concept-merged] a").attributes("href")).toBe("/konzepte/k2");
    expect(wrapper.get("[data-test=concept-alignments]").text()).toContain("Spannung (GND)");
    expect(said(wrapper)).toContain("Nicht mehr so in der Liste: „Spannung“");
  });

  it("is asked about before the page of another concept, and stays where the reader stays", async () => {
    const wrapper = await chosen();
    void router.push("/konzepte/k2");
    await flushPromises();
    expect(wrapper.get("[role=dialog]").text()).toContain(t("alignments.leave.chosen"));

    await press(wrapper.get("[role=dialog]"), t("conceptReview.leave.cancel"));
    expect(router.currentRoute.value.path).toBe("/konzepte/k1");
    expect(rowOf(wrapper, "Wikidata").text()).toContain("Gefunden");

    void router.push("/konzepte/k2");
    await flushPromises();
    await press(wrapper.get("[role=dialog]"), t("conceptReview.leave.confirm"));
    expect(wrapper.get("h1").text()).toBe("Strom");
    expect(items(wrapper).map((row) => buttonNames(row))).toEqual([[CHOOSE], [CHOOSE]]);
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
  });

  it("is asked about before any other page and by the browser, and no more once it is let go", async () => {
    const unloaded = () => {
      const unload = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(unload);
      return unload.defaultPrevented;
    };
    const wrapper = await chosen();
    expect(unloaded()).toBe(true);
    void router.push("/konzepte");
    await flushPromises();
    await press(wrapper.get("[role=dialog]"), t("conceptReview.leave.cancel"));
    expect(router.currentRoute.value.path).toBe("/konzepte/k1");

    await press(rowOf(wrapper, "Wikidata"), CANCEL);
    expect(unloaded()).toBe(false);
    await router.push("/konzepte");
    expect(router.currentRoute.value.path).toBe("/konzepte");
  });

  it("let go beside another entry of its system, has nothing read again", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)"), alignmentOf("2", "Spannung (Zweiter)")];
    const wrapper = await open();
    await press(rowOf(wrapper, "Wikidata"), OTHER);
    await press(rowOf(wrapper, "Wikidata"), CANCEL);

    expect(rowsOf(wrapper, "Wikidata")).toHaveLength(2);
    expect(button(rowOf(wrapper, "Wikidata"), OTHER).element).toBe(document.activeElement);
    expect(api.getConcept).toHaveBeenCalledTimes(1);
  });

  it("asks nothing for a decision made: the link is shown here, and can be rejected here", async () => {
    concepts.k1.alignments = [alignmentOf("1", "Spannung (Eintrag)")];
    const wrapper = await open();
    await press(rowOf(wrapper, "Wikidata"), CONFIRM);

    await router.push("/konzepte/k2");
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("Strom");
    // what was decided at the one before is not listed at this one
    expect(wrapper.find("section[aria-labelledby=alignment-decisions]").exists()).toBe(false);
  });
});

describe("no decision", () => {
  it("shows a reader no decision", async () => {
    signIn("nutzer");
    concepts.k1.alignments = [linked("1", "Spannung (Eintrag)")];
    const wrapper = await open();

    expect(wrapper.get("[data-test=concept-alignments]").text()).toContain("Spannung (Eintrag)");
    expect(wrapper.findAll("button")).toEqual([]);
    expect(api.listAlignments).not.toHaveBeenCalled();
  });

  it("is offered once the account is known to be an editor's", async () => {
    clearSession();
    const wrapper = await open();
    expect(items(wrapper)).toHaveLength(0);

    signIn("admin");
    await flushPromises();
    expect(items(wrapper)).toHaveLength(2);
  });

  it("is offered on a proposal: it is to be confirmed first, and the page leads there", async () => {
    Object.assign(concepts.k1, { state: "proposed", document_id: "d1" });
    let wrapper = await open();
    expect(items(wrapper)).toHaveLength(0);
    const hint = wrapper.get("[data-test=concept-unconfirmed]");
    expect(hint.text()).toContain(t("conceptPage.confirmFirst"));
    expect(hint.get("a").attributes("href")).toBe("/konzepte");

    // the review is the editors'
    wrapper.unmount();
    signIn("nutzer");
    wrapper = await open();
    expect(wrapper.find("[data-test=concept-unconfirmed]").exists()).toBe(false);
  });

  it("is offered on a concept merged into another: it shows what it brought along", async () => {
    Object.assign(concepts.k1, {
      state: "merged",
      merged_into: conceptOf("k2", "Strom", { state: "confirmed" }),
      alignments: [linked("1", "Spannung (Eintrag)")],
    });
    const wrapper = await open();

    expect(wrapper.get("[data-test=concept-alignments]").text()).toContain("Spannung (Eintrag)");
    expect(wrapper.findAll("[data-test=concept-alignments] button")).toEqual([]);
    expect(wrapper.find("[data-test=concept-unconfirmed]").exists()).toBe(false);
  });

  it("is offered on an area, which no system has entries for", async () => {
    concepts.k1.concept_class = "area";
    const wrapper = await open();

    expect(items(wrapper)).toHaveLength(0);
    expect(api.listAlignments).not.toHaveBeenCalled();
    concepts.k1.state = "proposed";
    wrapper.unmount();
    expect((await open()).find("[data-test=concept-unconfirmed]").exists()).toBe(false);
  });
});
