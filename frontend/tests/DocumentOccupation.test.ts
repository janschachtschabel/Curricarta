import { flushPromises, mount, shallowMount, type DOMWrapper, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { isolate } from "@/bidi";
import DocumentOccupation from "@/components/DocumentOccupation.vue";
import DocumentWays from "@/components/DocumentWays.vue";
import { messages, t } from "@/i18n/de";
import { refusalText } from "@/refusals";
import { clearSession, setSession } from "@/session";
import DocumentView from "@/views/DocumentView.vue";

import { alignmentOf } from "./alignmentFixtures";
import { describeViolations, violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { CONFIRMED, REJECTED, occupationLinkOf, serveOccupations, trainedOf } from "./occupationFixtures";
import { deferred } from "./registerEntries";

const CONFIRM = "Bestätigen";
const REJECT = "Verwerfen";
const BACK = "Zurücknehmen";
const OTHER = "Anderen Beruf wählen";
const CHOOSE = "Beruf wählen";
const SOURCE = "© Statistik der Bundesagentur für Arbeit";
const LOST = () => new ApiError("network", 0);
const STALE = () => new ApiError("server", 409, "stale_revision", "English.", { stale: [] });

type Part = Pick<VueWrapper, "findAll">;
let shown: VueWrapper | null = null;

const editor = () => setSession({ id: "r", name: "Redaktion", roles: ["redaktion"] });
const reader = () => setSession({ id: "x", name: "Lesend", roles: [] });

async function open(): Promise<VueWrapper> {
  shown = mount(DocumentOccupation, { props: { documentId: "d1", refresh: 0 }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const inQuestion = (code: string) => t("occupations.nameAndCode", { name: isolate("Musterbauer/in"), code });
const links = (wrapper: Part) => wrapper.findAll("[data-test=occupation]");
const buttons = (wrapper: Part) => wrapper.findAll("button").map((one) => one.text());
const said = (wrapper: VueWrapper) => wrapper.get("[data-test=occupation-status]").text();

async function press(part: Part, words: string): Promise<void> {
  const found = part.findAll("button").find((one) => one.text() === words);
  expect(found, words).toBeDefined();
  (found as DOMWrapper<HTMLButtonElement>).element.focus();
  await found?.trigger("click");
  await flushPromises();
}

/** Looks a name up and takes the first by keyboard. */
async function pick(wrapper: VueWrapper, words: string): Promise<void> {
  const input = wrapper.get<HTMLInputElement>("[role=combobox]");
  await input.setValue(words);
  await vi.advanceTimersByTimeAsync(300);
  await flushPromises();
  await input.trigger("keydown", { key: "ArrowDown" });
  await input.trigger("keydown", { key: "Enter" });
  await flushPromises();
}

async function accessible(wrapper: VueWrapper): Promise<void> {
  vi.useRealTimers(); // axe waits by them
  const found = await violations(wrapper.html());
  expect(found, describeViolations(found)).toEqual([]);
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  editor();
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
  document.body.innerHTML = "";
  clearSession();
});

describe("the page of a document", () => {
  it.each(Object.keys(messages.documents.sectors) as api.Sector[])("shows the occupation in vocational documents alone: %s", async (sector) => {
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve(documentOf({ sector })));
    vi.spyOn(api, "getRuns").mockImplementation(() => Promise.resolve([]));
    shown = shallowMount(DocumentView, { props: { id: "d1" } });
    await flushPromises();

    expect(shown.findComponent(DocumentOccupation).exists()).toBe(sector === "vocational");
    const ways = mount(DocumentWays, { props: { document: documentOf({ sector }) }, global: { stubs: { RouterLink: true } } });
    expect(ways.find("a[href='#document-occupation']").exists()).toBe(sector === "vocational");
  });
});

describe("a document's occupation", () => {
  it("is read by who may not decide on it: its name, code, words, standing and source", async () => {
    reader();
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf", { mention_text: "Musterberufe" })])]);
    const wrapper = await open();

    const text = links(wrapper)[0].text();
    expect(text).toContain("Musterberuf");
    expect(text).toContain("90001");
    expect(text).toContain("Musterberufe");
    expect(text).toContain(t("interpretation.marks.machine.proposed"));
    expect(wrapper.text()).toContain(SOURCE);
    expect(wrapper.findAll("button")).toHaveLength(0);
    expect(api.getOpenOccupations).not.toHaveBeenCalled();
    await accessible(wrapper);
  });

  it("is confirmed at the revision shown, read again and said, the keyboard at it", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf", { revision: 4 })])]);
    const wrapper = await open();

    await press(links(wrapper)[0], CONFIRM);

    expect(vi.mocked(api.reviewOccupation).mock.calls).toEqual([["d1", "l1", { status: "confirmed", revision: 4 }]]);
    expect(links(wrapper)[0].text()).toContain(t("interpretation.marks.machine.confirmed"));
    expect(buttons(links(wrapper)[0])).toEqual([REJECT, BACK, OTHER]);
    expect(said(wrapper)).toContain("Musterberuf");
    expect(document.activeElement).toBe(links(wrapper)[0].element);
    await accessible(wrapper);
  });

  it("is rejected, and that taken back", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();

    await press(links(wrapper)[0], REJECT);
    expect(buttons(links(wrapper)[0])).toEqual([CONFIRM, BACK]);
    await press(links(wrapper)[0], BACK);

    expect(vi.mocked(api.reviewOccupation).mock.calls.map(([, , verdict]) => verdict)).toEqual([
      { status: "rejected", revision: 1 },
      { status: "proposed", revision: 2 },
    ]);
  });

  it("gives way to another found by its name, by keyboard alone", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l0", "Altberuf", { review_status: REJECTED, revision: 3 }), occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();

    await press(links(wrapper)[1], OTHER);
    expect(document.activeElement).toBe(wrapper.get("[role=combobox]").element);
    await pick(wrapper, "Mechaniker");

    expect(vi.mocked(api.findOccupations).mock.calls).toEqual([["Mechaniker"]]);
    expect(vi.mocked(api.setOccupation).mock.calls).toEqual([
      [
        "d1",
        {
          specification_id: "p1",
          code: "90002",
          name: "Mustermechaniker/in",
          seen: [
            { id: "l0", revision: 3 },
            { id: "l1", revision: 1 },
          ],
          replaces: "l1",
        },
      ],
    ]);
    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(document.activeElement).toBe(links(wrapper)[2].element);
    expect(said(wrapper)).toContain("Mustermechaniker/in");
    expect(links(wrapper)[1].text()).toContain(t("interpretation.marks.machine.rejected"));
  });

  it("is let go in the search by Escape, the keyboard back at its button", async () => {
    serveOccupations([trainedOf("p1")]);
    const wrapper = await open();
    await press(wrapper, CHOOSE);
    await accessible(wrapper);

    await wrapper.get("[role=combobox]").trigger("keydown", { key: "Escape" });
    await flushPromises();

    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(document.activeElement?.textContent.trim()).toBe(CHOOSE);
  });

  it("left open by the text is offered by the names in question", async () => {
    serveOccupations([trainedOf("p1")]);
    vi.mocked(api.getOpenOccupations).mockImplementation(() =>
      Promise.resolve([{ specification_id: "p1", names: [{ code: "90003", name: "Musterbauer/in" }, { code: "90004", name: "Musterbauer/in" }] }]),
    );
    const wrapper = await open();

    // one name under two codes: told apart by them
    expect(buttons(wrapper)).toEqual([inQuestion("90003"), inQuestion("90004"), CHOOSE]);
    await press(wrapper, inQuestion("90004"));

    expect(vi.mocked(api.setOccupation).mock.calls[0][1]).toEqual({ specification_id: "p1", code: "90004", name: "Musterbauer/in", seen: [], replaces: null });
    expect(buttons(wrapper)).not.toContain(inQuestion("90003"));
    expect(api.getOpenOccupations).toHaveBeenCalledTimes(1);
  });

  it("chosen for one of several is offered there no longer, though the names of the others are still asked for", async () => {
    serveOccupations([trainedOf("p1", [], { title: "Erster Plan" }), trainedOf("p2", [], { title: "Zweiter Plan" })]);
    vi.mocked(api.getOpenOccupations)
      .mockResolvedValueOnce(["p1", "p2"].map((specification_id) => ({ specification_id, names: [{ code: "90003", name: "Musterbauer/in" }] })))
      .mockReturnValueOnce(new Promise(() => {}));
    const wrapper = await open();

    await press(wrapper, inQuestion("90003"));

    expect(buttons(wrapper).filter((words) => words === inQuestion("90003"))).toHaveLength(1);
  });

  it("confirmed asks for no names in question, nor does a reading that changed nothing", async () => {
    const held = serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf", { review_status: CONFIRMED })])]);
    const wrapper = await open();
    expect(api.getOpenOccupations).not.toHaveBeenCalled();

    held.specifications[0].links[0].review_status = REJECTED;
    held.specifications[0].links[0].revision = 2;
    for (const refresh of [1, 2]) {
      await wrapper.setProps({ refresh });
      await flushPromises();
    }

    expect(api.getOpenOccupations).toHaveBeenCalledTimes(1);
  });

  it("says where the names in question were not found out, and asks again", async () => {
    serveOccupations([trainedOf("p1")]);
    vi.mocked(api.getOpenOccupations).mockRejectedValueOnce(new ApiError("server", 503, "occupations_unavailable"));
    const wrapper = await open();
    expect(wrapper.text()).toContain(refusalText("occupations_unavailable"));
    expect(buttons(wrapper)).toContain(CHOOSE);

    await press(wrapper, t("states.retry"));

    expect(api.getOpenOccupations).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).not.toContain(refusalText("occupations_unavailable"));
    expect(document.activeElement?.id).toBe("document-occupation");
  });

  it("decided on by another meanwhile is shown as it stands, and nothing is overwritten", async () => {
    const held = serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    vi.mocked(api.reviewOccupation).mockImplementationOnce(() => {
      Object.assign(held.specifications[0].links[0], { revision: 2, review_status: CONFIRMED });
      return Promise.reject(STALE());
    });

    await press(links(wrapper)[0], REJECT);

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("stale_revision"));
    expect(links(wrapper)[0].text()).toContain(t("interpretation.marks.machine.confirmed"));
    expect(said(wrapper)).toBe("");
  });

  it("whose answer was lost is looked up before anything is said", async () => {
    const held = serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    vi.mocked(api.reviewOccupation).mockImplementationOnce(() => {
      Object.assign(held.specifications[0].links[0], { revision: 2, review_status: CONFIRMED });
      return Promise.reject(LOST());
    });

    await press(links(wrapper)[0], CONFIRM);

    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(said(wrapper)).toContain("Musterberuf");
  });

  it("chosen, whose answer was lost, is found by its name and code, and not taken for another's", async () => {
    serveOccupations([trainedOf("p1")]);
    const wrapper = await open();
    const set = vi.mocked(api.setOccupation).getMockImplementation()!;
    vi.mocked(api.setOccupation).mockImplementationOnce(() => Promise.reject(LOST()));
    await press(wrapper, CHOOSE);
    await pick(wrapper, "Mechaniker");
    expect(wrapper.get("[role=alert]").text()).toContain(t("states.offline"));
    expect(wrapper.find("[role=combobox]").exists()).toBe(true);

    vi.mocked(api.setOccupation).mockImplementationOnce(async (...asked) => {
      await set(...asked);
      throw LOST();
    });
    await wrapper.get("[role=combobox]").trigger("keydown", { key: "Enter" });
    await flushPromises();

    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(links(wrapper)[0].text()).toContain("Mustermechaniker/in");
  });

  it("says that it is not known, where neither an answer nor a look came through", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    vi.mocked(api.reviewOccupation).mockRejectedValueOnce(LOST());
    vi.mocked(api.getOccupations).mockRejectedValue(LOST());

    await press(links(wrapper)[0], CONFIRM);

    expect(wrapper.get("[role=alert]").text()).toContain(t("conceptReview.failed.unknown"));
  });

  it("is sent once, however often it is pressed", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    const answer = deferred<api.AtRevision>();
    vi.mocked(api.reviewOccupation).mockReturnValueOnce(answer.promise);

    await press(links(wrapper)[0], CONFIRM);
    await press(links(wrapper)[0], REJECT);
    answer.resolve({ id: "l1", revision: 2 });
    await flushPromises();

    expect(api.reviewOccupation).toHaveBeenCalledTimes(1);
  });

  it("cannot be chosen where the directory is not loaded, which is said; one there is still decided on", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])], null);
    const wrapper = await open();

    expect(wrapper.text()).toContain(t("occupations.notLoaded"));
    expect(buttons(wrapper)).toEqual([CONFIRM, REJECT]);
    expect(api.getOpenOccupations).not.toHaveBeenCalled();
  });

  it("names each specification of several, and its buttons by it", async () => {
    serveOccupations([
      trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")], { title: "Erster Plan" }),
      trainedOf("p2", [occupationLinkOf("l2", "Musterberuf")], { title: "Zweiter Plan" }),
    ]);
    const wrapper = await open();

    expect(wrapper.findAll("h3").map((one) => one.text())).toEqual(["Erster Plan", "Zweiter Plan"]);
    const names = wrapper.findAll("button").map((one) =>
      (one.attributes("aria-labelledby") ?? "")
        .split(" ")
        .map((id) => document.getElementById(id)?.textContent.trim())
        .join(" "),
    );
    expect(new Set(names).size).toBe(names.length);
    expect(names[0]).toBe("Bestätigen Musterberuf Erster Plan");
    await accessible(wrapper);
  });

  it("shows what it is linked with in ESCO, with the sentence ESCO asks for", async () => {
    reader();
    const alignments = [alignmentOf("a1", "sample worker", { system: "esco", review_status: CONFIRMED })];
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf", { review_status: CONFIRMED, alignments })])]);
    const wrapper = await open();

    expect(links(wrapper)[0].text()).toContain("sample worker");
    expect(wrapper.get("[lang=en]").text()).toBe(t("alignments.sources.escoNotice"));
    await accessible(wrapper);
  });
});

describe("the section of a document's occupation", () => {
  it("waits, fails with a retry and shows what came then", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const answer = deferred<api.DocumentOccupations>();
    vi.mocked(api.getOccupations).mockReturnValueOnce(answer.promise);
    const wrapper = await open();
    expect(wrapper.text()).toContain(t("occupations.loading"));

    answer.reject(new ApiError("server", 503, "service_unavailable"));
    await flushPromises();
    expect(wrapper.get("[role=alert]").text()).toContain(t("occupations.loadFailed"));
    await press(wrapper, t("states.retry"));

    expect(links(wrapper)).toHaveLength(1);
    expect(document.activeElement?.id).toBe("document-occupation");
  });

  it("says that there is no specification yet, and to a reader that no occupation is told", async () => {
    reader();
    const held = serveOccupations([]);
    const wrapper = await open();
    expect(wrapper.text()).toContain(t("occupations.noneTitle"));

    held.specifications = [trainedOf("p1")];
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();
    expect(wrapper.text()).toContain(t("occupations.noLink"));
    expect(wrapper.findAll("button")).toHaveLength(0);
  });

  it("keeps what it shows where a later reading fails, and says so", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    vi.mocked(api.getOccupations).mockRejectedValueOnce(LOST());

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    expect(links(wrapper)).toHaveLength(1);
    expect(wrapper.text()).toContain(t("occupations.loadFailed"));
  });

  it("offers no decision once the content is no longer the reader's", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    vi.mocked(api.getOccupations).mockRejectedValue(new ApiError("forbidden", 403, "file_hidden"));

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    expect(wrapper.text()).toContain(refusalText("file_hidden"));
    expect(wrapper.findAll("button")).toHaveLength(0);
  });

  it("says that the content is not the reader's", async () => {
    serveOccupations([]);
    vi.mocked(api.getOccupations).mockRejectedValue(new ApiError("forbidden", 403, "file_hidden"));
    const wrapper = await open();

    expect(wrapper.text()).toContain(refusalText("file_hidden"));
    expect(wrapper.findAll("button")).toHaveLength(0);
  });
});
