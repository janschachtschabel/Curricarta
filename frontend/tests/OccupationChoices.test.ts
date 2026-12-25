// The editors' decisions on a document's occupation where others decide, answers are lost or the keyboard moves on.
import { flushPromises, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";

import { CONFIRMED, REJECTED, occupationLinkOf, serveOccupations, trainedOf } from "./occupationFixtures";
import { deferred } from "./registerEntries";
import { CHOOSE, CONFIRM, LOST, OTHER, REJECT, SOURCE, STALE, accessible, begin, buttons, end, inQuestion, links, open, pick, press, said } from "./occupationSection";

beforeEach(begin);
afterEach(end);

/** A place outside the section for the keyboard to move on to. */
function elsewhere(): HTMLButtonElement {
  const button = document.createElement("button");
  document.body.append(button);
  return button;
}

const PAIR = () => [
  trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")], { title: "Erster Plan" }),
  trainedOf("p2", [occupationLinkOf("l2", "Musterberuf")], { title: "Zweiter Plan" }),
];
const opener = (wrapper: VueWrapper, words: string) => wrapper.findAll("button").find((one) => one.text() === words)!;

describe("a decision under way", () => {
  it("marks every button that decides as not to be used, and is said once it is shown", async () => {
    const held = serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    vi.mocked(api.getOpenOccupations).mockImplementation(() => Promise.resolve([{ specification_id: "p1", names: [{ code: "90003", name: "Musterbauer/in" }] }]));
    const wrapper = await open();
    const answer = deferred<api.AtRevision>();
    const read = deferred<api.DocumentOccupations>();
    vi.mocked(api.reviewOccupation).mockReturnValueOnce(answer.promise);
    vi.mocked(api.getOccupations).mockReturnValueOnce(read.promise);
    expect(wrapper.findAll("[aria-disabled]")).toHaveLength(0);

    await press(links(wrapper)[0], REJECT);
    expect(wrapper.findAll("[aria-disabled=true]").map((one) => one.text())).toEqual([CONFIRM, REJECT, inQuestion("90003")]);
    answer.resolve({ id: "l1", revision: 2 });
    await flushPromises();
    expect(said(wrapper)).toBe("");
    read.resolve(structuredClone(held));
    await flushPromises();

    expect(said(wrapper)).toContain("verworfen");
    expect(wrapper.findAll("[aria-disabled]")).toHaveLength(0);
  });

  it("leaves the keyboard with who moved on meanwhile", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    const reviewed = deferred<api.AtRevision>();
    vi.mocked(api.reviewOccupation).mockReturnValueOnce(reviewed.promise);
    await press(links(wrapper)[0], CONFIRM);
    const other = elsewhere();
    other.focus();
    reviewed.resolve({ id: "l1", revision: 2 });
    await flushPromises();
    expect(document.activeElement).toBe(other);

    const chosen = deferred<api.AtRevision>();
    const set = vi.mocked(api.setOccupation).getMockImplementation()!;
    vi.mocked(api.setOccupation).mockImplementationOnce(async (...asked) => {
      await set(...asked);
      return chosen.promise;
    });
    await press(wrapper, OTHER);
    await pick(wrapper, "Mechaniker");
    other.focus();
    chosen.resolve({ id: "new", revision: 2 });
    await flushPromises();
    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(document.activeElement).toBe(other);
  });

  it("goes to the one chosen also where the page's own reading overtakes the one after it", async () => {
    const held = serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    await press(wrapper, OTHER);
    const [after, overtaking] = [deferred<api.DocumentOccupations>(), deferred<api.DocumentOccupations>()];
    vi.mocked(api.getOccupations).mockReturnValueOnce(after.promise).mockReturnValueOnce(overtaking.promise);
    await pick(wrapper, "Mechaniker");
    await wrapper.setProps({ refresh: 1 });
    after.resolve(structuredClone(held));
    await flushPromises();
    overtaking.resolve(structuredClone(held));
    await flushPromises();

    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(said(wrapper)).toContain("Mustermechaniker/in");
    const chosen = links(wrapper).find((one) => one.text().includes("Mustermechaniker/in"));
    expect(chosen).toBeDefined();
    expect(document.activeElement).toBe(chosen?.element);
  });
});

describe("the search for another occupation", () => {
  it("opens and closes by its button, which says so, and lets the last refusal go", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    vi.mocked(api.reviewOccupation).mockRejectedValue(new ApiError("server", 409, "no_iri_base"));

    for (const words of [OTHER, t("occupations.oneMore")]) {
      await press(links(wrapper)[0], CONFIRM);
      expect(wrapper.get("[role=alert]").text()).toContain(refusalText("no_iri_base"));
      expect(opener(wrapper, words).attributes("aria-expanded")).toBe("false");
      await press(wrapper, words);
      expect(wrapper.find("[role=alert]").exists()).toBe(false);
      expect(wrapper.findAll("[aria-expanded=true]").map((one) => one.text())).toContain(words);
      await press(wrapper, words);
      expect(opener(wrapper, words).attributes("aria-expanded")).toBe("false");
      expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    }
  });

  it("lets the refusal of its choice go as it is closed, and says in its own words that the name is gone", async () => {
    serveOccupations([trainedOf("p1")]);
    const wrapper = await open();
    expect(buttons(wrapper)).toEqual([CHOOSE]);
    vi.mocked(api.setOccupation).mockRejectedValueOnce(new ApiError("server", 409, "no_such_target"));
    await press(wrapper, CHOOSE);
    await pick(wrapper, "Mechaniker");
    expect(wrapper.get("[role=alert]").text()).toContain(t("occupations.noSuchName"));

    await press(wrapper, t("interpretation.picker.cancel"));

    expect(wrapper.find("[role=alert]").exists()).toBe(false);
  });

  it.each(["gone", "rejected"])("goes on for one more where the one to replace is %s meanwhile", async (how) => {
    const held = serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    await press(wrapper, OTHER);
    vi.mocked(api.setOccupation).mockImplementationOnce(() => {
      if (how === "gone") held.specifications[0].links = [];
      else Object.assign(held.specifications[0].links[0], { revision: 2, review_status: REJECTED });
      return Promise.reject(STALE());
    });
    await pick(wrapper, "Mechaniker");
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("stale_revision"));
    // what was typed and found stays
    expect(wrapper.get<HTMLInputElement>("[role=combobox]").element.value).toBe("Mechaniker");

    await wrapper.get("[role=combobox]").trigger("keydown", { key: "Enter" });
    await flushPromises();

    const seen = how === "gone" ? [] : [{ id: "l1", revision: 2 }];
    expect(vi.mocked(api.setOccupation).mock.calls[1][1]).toMatchObject({ seen, replaces: null });
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(links(wrapper).at(-1)?.text()).toContain("Mustermechaniker/in");
  });

  it("let go, whose button went with the link, leaves the keyboard at the one for one more", async () => {
    const held = serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    await press(wrapper, OTHER);
    held.specifications[0].links = [];
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    await wrapper.get("[role=combobox]").trigger("keydown", { key: "Escape" });
    await flushPromises();

    expect(document.activeElement).toBe(opener(wrapper, CHOOSE).element);
  });
});

const ONE_MORE = t("occupations.oneMore");

describe("a choice whose answer was lost", () => {
  it("is known by its code, as one occupation stands for all the forms of its name", async () => {
    const held = serveOccupations([trainedOf("p1")]);
    const wrapper = await open();
    const set = vi.mocked(api.setOccupation).getMockImplementation()!;
    vi.mocked(api.setOccupation).mockImplementationOnce(async (...asked) => {
      await set(...asked);
      held.specifications[0].links[0].occupation.name = "Mustermechanikerin";
      throw LOST();
    });
    await press(wrapper, CHOOSE);
    await pick(wrapper, "Mechaniker");

    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(links(wrapper)).toHaveLength(1);
  });

  it.each([
    ["another added it and the one to replace still stands", OTHER, "90002", {}, { review_status: CONFIRMED }],
    ["what is there of the code was there before", ONE_MORE, "", { review_status: CONFIRMED, occupation: { id: "o", code: "90002", name: "Andere Benennung", version: "2026" } }, null],
    ["the one to replace, of the same code, stands as it was", OTHER, "", { review_status: CONFIRMED, occupation: { id: "o", code: "90002", name: "Andere Benennung", version: "2026" } }, null],
    ["another of its code is only proposed", ONE_MORE, "90002", {}, {}],
    ["another occupation was confirmed", ONE_MORE, "90009", {}, { review_status: CONFIRMED }],
  ])("is not taken for saved where %s", async (_, search, code, changes, added) => {
    const held = serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf", changes)])]);
    const wrapper = await open();
    vi.mocked(api.setOccupation).mockImplementationOnce(() => {
      if (added) {
        const link = occupationLinkOf("x", "Mustermechaniker/in", added);
        held.specifications[0].links.push({ ...link, occupation: { ...link.occupation, code } });
      }
      return Promise.reject(LOST());
    });
    await press(wrapper, search);
    await pick(wrapper, "Mechaniker");

    expect(wrapper.get("[role=alert]").text()).toContain(t("states.offline"));
    expect(said(wrapper)).toBe("");
  });

  it.each([
    ["saved, the one to replace being rejected", true],
    ["not saved, the one to replace still standing", false],
  ])("of an occupation confirmed there already is told as %s", async (_, saved) => {
    const there = occupationLinkOf("l2", "Mustermechaniker/in", { review_status: CONFIRMED });
    there.occupation.code = "90002";
    const held = serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf"), there])]);
    const wrapper = await open();
    // the server rejects the one, and the other keeps its revision
    vi.mocked(api.setOccupation).mockImplementationOnce(() => {
      if (saved) Object.assign(held.specifications[0].links[0], { revision: 2, review_status: REJECTED });
      return Promise.reject(LOST());
    });
    await press(links(wrapper)[0], OTHER);
    await pick(wrapper, "Mechaniker");

    expect(wrapper.find("[role=alert]").exists()).toBe(!saved);
    expect(said(wrapper).includes("Mustermechaniker/in")).toBe(saved);
    if (saved) expect(document.activeElement).toBe(links(wrapper)[1].element);
  });

  it("looked for again and found ends as one saved at once", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    const set = vi.mocked(api.setOccupation).getMockImplementation()!;
    vi.mocked(api.setOccupation).mockImplementationOnce(async (...asked) => {
      await set(...asked);
      throw LOST();
    });
    vi.mocked(api.getOccupations).mockRejectedValueOnce(LOST());
    await press(wrapper, OTHER);
    await pick(wrapper, "Mechaniker");
    expect(wrapper.get("[role=alert]").text()).toContain(t("conceptReview.failed.unknown"));

    await press(wrapper, t("conceptReview.failed.lookAgain"));

    expect(api.setOccupation).toHaveBeenCalledTimes(1);
    expect(said(wrapper)).toContain("Mustermechaniker/in");
    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(document.activeElement).toBe(links(wrapper)[1].element);
  });

  it("ends as its own when it is looked for again, whatever was pressed while it was sent", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const wrapper = await open();
    const set = vi.mocked(api.setOccupation).getMockImplementation()!;
    const lost = deferred<void>();
    vi.mocked(api.setOccupation).mockImplementationOnce(async (...asked) => {
      await set(...asked);
      await lost.promise;
      throw LOST();
    });
    vi.mocked(api.getOccupations).mockRejectedValueOnce(LOST());
    await press(wrapper, OTHER);
    await pick(wrapper, "Mechaniker");
    await press(links(wrapper)[0], CONFIRM);
    lost.resolve();
    await flushPromises();
    expect(api.reviewOccupation).not.toHaveBeenCalled();

    await press(wrapper, t("conceptReview.failed.lookAgain"));

    expect(wrapper.find("[role=combobox]").exists()).toBe(false);
    expect(document.activeElement).toBe(links(wrapper)[1].element);
  });

  it("looked for again and not found leaves the search open, the keyboard at its button", async () => {
    serveOccupations([trainedOf("p1")]);
    const wrapper = await open();
    vi.mocked(api.setOccupation).mockRejectedValueOnce(LOST());
    vi.mocked(api.getOccupations).mockRejectedValueOnce(LOST());
    await press(wrapper, CHOOSE);
    await pick(wrapper, "Mechaniker");

    await press(wrapper, t("conceptReview.failed.lookAgain"));

    expect(wrapper.get("[role=alert]").text()).toContain(t("occupations.failed"));
    expect(wrapper.find("[role=combobox]").exists()).toBe(true);
    expect(document.activeElement).toBe(opener(wrapper, CHOOSE).element);
  });
});

describe("a refusal", () => {
  it("stands at the specification it is of alone", async () => {
    serveOccupations(PAIR());
    const wrapper = await open();
    vi.mocked(api.reviewOccupation).mockRejectedValueOnce(STALE());

    await press(links(wrapper)[1], CONFIRM);

    expect(wrapper.findAll("[role=alert]")).toHaveLength(1);
    expect(wrapper.findAll(".trained")[1].find("[role=alert]").exists()).toBe(true);
    // and goes with the next decision that goes through, wherever that is
    await press(links(wrapper)[0], CONFIRM);
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
  });

  it("since the specification is gone shows the section as it is now", async () => {
    const held = serveOccupations(PAIR());
    const wrapper = await open();
    vi.mocked(api.setOccupation).mockImplementationOnce(() => {
      held.specifications.pop();
      return Promise.reject(new ApiError("server", 404, "no_specification"));
    });
    await press(wrapper.findAll(".trained")[1], OTHER);
    await pick(wrapper, "Mechaniker");

    expect(links(wrapper)).toHaveLength(1);
  });

  it("of one is not passed over since another's answer was lost before", async () => {
    const held = serveOccupations(PAIR());
    const wrapper = await open();
    vi.mocked(api.reviewOccupation).mockRejectedValueOnce(LOST());
    await press(links(wrapper)[0], CONFIRM);
    // another confirmed it: the editor hears that it was not they
    vi.mocked(api.reviewOccupation).mockImplementationOnce(() => {
      Object.assign(held.specifications[1].links[0], { revision: 2, review_status: CONFIRMED });
      return Promise.reject(STALE());
    });

    await press(links(wrapper)[1], CONFIRM);

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("stale_revision"));
  });
});

describe("the names in question", () => {
  const namesOf = (code: string) => [{ specification_id: "p1", names: [{ code, name: "Musterbauer/in" }] }];

  it("are said to be looked for while the section stays usable", async () => {
    serveOccupations([trainedOf("p1", [occupationLinkOf("l1", "Musterberuf")])]);
    const answer = deferred<api.OpenSpecification[]>();
    vi.mocked(api.getOpenOccupations).mockReturnValueOnce(answer.promise);
    const wrapper = await open();
    const waiting = () => wrapper.findAll("[role=status]").filter((one) => one.text() === t("occupations.comparing"));
    expect(waiting()).toHaveLength(1);
    expect(wrapper.findAll("[aria-disabled]")).toHaveLength(0);
    await accessible(wrapper);

    await press(links(wrapper)[0], CONFIRM);
    expect(api.reviewOccupation).toHaveBeenCalledTimes(1);
    // settled: nothing is looked for any more
    expect(waiting()).toHaveLength(0);
    answer.resolve(namesOf("90003"));
    await flushPromises();
    expect(buttons(wrapper)).not.toContain(inQuestion("90003"));
  });

  it("that failed are not said to be looked for", async () => {
    serveOccupations([trainedOf("p1")]);
    vi.mocked(api.getOpenOccupations).mockRejectedValue(new ApiError("server", 503, "occupations_unavailable"));

    expect((await open()).text()).not.toContain(t("occupations.comparing"));
  });

  it.each([{ title: "Anderer Titel" }, { field_text: "Anderes Feld" }])(
    "are asked for again where the text changed, and an answer to the text before is dropped: %o",
    async (changes) => {
      const held = serveOccupations([trainedOf("p1")]);
      const late = deferred<api.OpenSpecification[]>();
      vi.mocked(api.getOpenOccupations).mockReturnValueOnce(late.promise).mockResolvedValueOnce(namesOf("90004"));
      const wrapper = await open();

      Object.assign(held.specifications[0], changes);
      await wrapper.setProps({ refresh: 1 });
      await flushPromises();
      expect(buttons(wrapper)).toContain(inQuestion("90004"));
      late.resolve(namesOf("90003"));
      await flushPromises();

      expect(buttons(wrapper)).toEqual([inQuestion("90004"), CHOOSE]);
    },
  );

  it("are still shown where the comparison before them fails late", async () => {
    const held = serveOccupations([trainedOf("p1")]);
    const late = deferred<api.OpenSpecification[]>();
    vi.mocked(api.getOpenOccupations).mockReturnValueOnce(late.promise).mockResolvedValueOnce(namesOf("90004"));
    const wrapper = await open();
    held.specifications[0].title = "Anderer Titel";
    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    late.reject(LOST());
    await flushPromises();

    expect(buttons(wrapper)).toEqual([inQuestion("90004"), CHOOSE]);
    expect(wrapper.text()).not.toContain(t("occupations.openFailed"));
  });

  it("name their source though nothing is linked yet", async () => {
    serveOccupations([trainedOf("p1")]);

    expect((await open()).text()).toContain(SOURCE);
  });
});
