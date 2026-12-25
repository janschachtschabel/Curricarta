// Back from a concept's page to the list of the editors' review of alignments (AlignmentReviewView.vue, alignmentPlace.ts),
// in the browser's own history: the row the reader left by is in sight again, with the keyboard on it.
import { flushPromises, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createWebHistory, type RouterHistory } from "vue-router";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";

import { leavePage, page, placeKey, proposalOf, serve } from "./alignmentFixtures";
import { items, names, press } from "./conceptReviewPage";

const many = (count: number) => Array.from({ length: count }, (_, at) => proposalOf(String(at + 1), `Wort ${at + 1}`));
const MORE = "Weitere laden";
let history: RouterHistory;
let inSight: Element[];

const opened = async (path?: string) => {
  history = createWebHistory();
  return page(path, history);
};

/** What the keyboard is on: a row's heading by its concept, or another heading; not the page. */
function focused(): string {
  const active = document.activeElement;
  return active?.matches("article h3") ? (active.querySelector("bdi")?.textContent ?? "") : active?.matches("h2") ? (active.textContent ?? "") : "nothing";
}

/** Follows the link to the concept of the row called `name`. */
async function follow(wrapper: VueWrapper, name: string): Promise<void> {
  const link = items(wrapper)
    .map((item) => item.get("h3 a"))
    .find((one) => one.text() === name);
  await link?.trigger("click");
  await flushPromises();
}

async function go(wrapper: VueWrapper, delta: number): Promise<void> {
  const gone = new Promise((resolve) => window.addEventListener("popstate", resolve, { once: true }));
  wrapper.vm.$router.go(delta);
  await gone;
  await flushPromises();
}

beforeEach(() => {
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
  inSight = [];
  Element.prototype.scrollIntoView = function (this: Element) {
    inSight.push(this);
  };
});
afterEach(() => {
  leavePage();
  history.destroy();
  Reflect.deleteProperty(Element.prototype, "scrollIntoView");
});

describe("back from a concept", () => {
  it("the row left by is in sight, the keyboard on it", async () => {
    serve(many(12));
    const wrapper = await opened();
    await follow(wrapper, "Wort 9");
    expect(items(wrapper)).toHaveLength(0);

    await go(wrapper, -1);

    expect(focused()).toBe("Wort 9");
    expect(inSight).toEqual([document.activeElement]);
  });

  it("all rows are there that were loaded, under the same address", async () => {
    serve(many(65));
    const wrapper = await opened();
    await press(wrapper, MORE);
    const address = window.location.search;
    expect(address).toBe(`?ab=${placeKey("20")}`);
    await follow(wrapper, "Wort 3");

    await go(wrapper, -1);

    expect(names(wrapper)).toHaveLength(40);
    expect(focused()).toBe("Wort 3");
    expect(window.location.search).toBe(address);
    // from the first row on: there is no start to go back to
    expect(wrapper.text()).not.toContain(t("alignments.list.fromStart"));

    // and on from there, as before
    await press(wrapper, MORE);
    expect(names(wrapper)).toHaveLength(60);
  });

  it("the list begins where it began, not at the page loaded last", async () => {
    serve(many(65));
    const wrapper = await opened(`/verknuepfungen?ab=${placeKey("10")}`);
    await press(wrapper, MORE);
    await follow(wrapper, "Wort 12");
    await go(wrapper, -1);

    expect(names(wrapper)).toHaveLength(40);
    expect(names(wrapper)[0]).toBe("Wort 11");
    expect(focused()).toBe("Wort 12");
    expect(wrapper.text()).toContain(t("alignments.list.fromStart"));
  });

  it.each([
    ["in the middle", 9, "Wort 10"],
    ["at the end", 12, "Wort 11"],
  ])("a row that is gone, %s, leaves the keyboard at its place", async (_, row, there) => {
    const server = serve(many(12));
    const wrapper = await opened();
    await follow(wrapper, `Wort ${row}`);
    server.items = server.items.filter(({ concept }) => concept.id !== `k${row}`);
    await go(wrapper, -1);

    expect(focused()).toBe(there);
  });

  it("nothing left leaves it at the list's heading", async () => {
    const server = serve(many(1));
    const wrapper = await opened();
    await follow(wrapper, "Wort 1");
    server.items = [];
    await go(wrapper, -1);

    expect(focused()).toBe(t("alignments.list.heading"));
  });

  it("holds after a reading that failed, too, and again after forward and back", async () => {
    serve(many(30));
    const wrapper = await opened();
    await press(wrapper, MORE);
    await follow(wrapper, "Wort 25");
    vi.mocked(api.listAlignments).mockRejectedValueOnce(new ApiError("network", 0));
    await go(wrapper, -1);
    await press(wrapper, t("states.retry"));
    expect(names(wrapper)).toHaveLength(30);
    expect(focused()).toBe("Wort 25");

    await go(wrapper, 1);
    await go(wrapper, -1);
    expect(focused()).toBe("Wort 25");
  });

  it("a further page or another beginning makes the address alone tell the place again", async () => {
    serve(many(65));
    const wrapper = await opened();
    await press(wrapper, MORE);
    await follow(wrapper, "Wort 3");
    await go(wrapper, -1);
    await press(wrapper, MORE);
    leavePage();
    history.destroy();

    // the browser's reload keeps the entry's state
    const again = await opened(window.location.pathname + window.location.search);
    expect(names(again)[0]).toBe("Wort 41");
    expect(focused()).toBe("nothing");
  });

  it("a decision after it makes the row no more the place to come back to", async () => {
    serve(many(12));
    vi.spyOn(api, "reviewAlignment").mockImplementation((id, { revision }) => Promise.resolve({ id, revision: revision + 1 }));
    const wrapper = await opened();
    await follow(wrapper, "Wort 3");
    await go(wrapper, -1);
    expect(focused()).toBe("Wort 3");
    await press(items(wrapper)[7], t("alignments.item.reject"));

    leavePage();
    history.destroy();
    await opened(window.location.pathname + window.location.search);
    expect(focused()).toBe("nothing");
  });

  it("a link opened in another tab leaves no trace", async () => {
    serve(many(3));
    const wrapper = await opened();
    const before = JSON.stringify(window.history.state);
    await items(wrapper)[1].get("h3 a").trigger("click", { ctrlKey: true });

    expect(JSON.stringify(window.history.state)).toBe(before);
  });
});
