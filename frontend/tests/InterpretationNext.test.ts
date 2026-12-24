import { readFileSync } from "node:fs";
import { join } from "node:path";

import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterView } from "vue-router";

import * as api from "@/api";
import { ApiError, type NextRow, type Tree } from "@/api";
import { t } from "@/i18n/de";
import { wayStep } from "@/interpretationWay";
import { refusalText } from "@/refusals";
import { router } from "@/router";
import { statusIri, statusWord } from "@/reviewStatus";

import { describeViolations, violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { decompositionOf, interpretationOf, noInterpretation, readOf } from "./interpretationFixtures";
import { deferred } from "./registerEntries";
import { SRC, cssRules, stylesOf } from "./sources";
import { form_, node_, statement_, tree_ } from "./treeFixtures";

let shown: VueWrapper | null = null;

// b lies two levels down, closed at first: the way there opens it
const NODES = [
  node_("a", {
    fields: { original_title: "Optik" },
    statements: [statement_("s1")],
    children: [node_("b", { fields: { original_title: "Linsen" }, statements: [statement_("s2")] })],
  }),
];
const row = (kind: "node" | "statement", id: string, position: number, total: number): NextRow => ({ kind, id, position, total });
const none = (total: number): NextRow => ({ kind: null, id: null, position: null, total });

/** The answers in the order they are asked for; each question fails the test once they are through. */
function answering(...answers: NextRow[]) {
  const left = [...answers];
  return vi.spyOn(api, "getNextInterpretation").mockImplementation(() => {
    const now = left.shift();
    return now ? Promise.resolve({ ...now }) : Promise.reject(new Error("asked once more"));
  });
}

async function open(path: string): Promise<VueWrapper> {
  await router.push(path);
  shown = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

function button(label: string): HTMLButtonElement {
  const found = [...document.querySelectorAll("button")].find((one) => one.textContent?.trim() === label);
  if (!found) throw new Error(label);
  return found;
}

async function press(label: string): Promise<void> {
  button(label).focus();
  button(label).click();
  await settled();
}

async function settled(): Promise<void> {
  await flushPromises();
  await flushPromises();
}

const next = (kind: "unreviewed" | "stale" | "held") => t(`interpretation.way.next.${kind}`);
const zeile = () => router.currentRoute.value.query.zeile;
const heading = () => document.querySelector(".row-panel h2");
/** The heading of what was read of the row: where one arrives by the way. */
const deutung = () => document.querySelector(".row-interpretation h3");
const place = () => document.querySelector("[data-test=jump-status]")?.textContent;
/** The place arrived at is said a task later than the row is shown (treeJumps.ts). */
const placed = (words: string) => vi.waitFor(() => expect(place()).toBe(words));
const said = () => document.querySelector("[data-test=interpretation-way]")?.textContent;

beforeEach(() => {
  vi.restoreAllMocks();
  wayStep.value = null;
  noInterpretation();
  api.setToken("curricarta_token");
  vi.spyOn(api, "getDocument").mockResolvedValue(documentOf());
  vi.spyOn(api, "getTree").mockImplementation((): Promise<Tree> => Promise.resolve(tree_(NODES)));
  vi.spyOn(api, "getForm").mockResolvedValue(form_());
  vi.spyOn(api, "getDocumentBlocks").mockRejectedValue(new ApiError("network", 0));
  vi.mocked(api.getStatementInterpretation).mockImplementation((_, id) => Promise.resolve(readOf({ statement_id: id })));
});

afterEach(() => {
  vi.unstubAllGlobals();
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
});

describe("the way through an interpretation, in the row's panel", () => {
  it("goes to the next unreviewed row: chosen, its path open, in sight, the keyboard at the panel's heading", async () => {
    const asked = answering(row("statement", "s2", 3, 41));
    const scrolled = vi.spyOn(Element.prototype, "scrollIntoView");
    await open("/dokumente/d1/baum?zeile=statement:s1");
    expect(document.querySelector("[data-key='statement:s2']")).toBeNull();
    scrolled.mockClear();

    await press(next("unreviewed"));

    expect(asked.mock.calls).toEqual([["d1", "unreviewed", "s1"]]);
    expect(zeile()).toBe("statement:s2");
    const chosen = document.querySelector("[data-key='statement:s2']");
    expect(chosen?.getAttribute("aria-selected")).toBe("true");
    expect(scrolled.mock.contexts).toContain(chosen);
    expect(document.activeElement).toBe(deutung());
    await placed(t("interpretation.way.place.unreviewed", { position: 3, total: 41 }));
    expect(place()).toContain("3 von 41");
    // the section comes last into sight, its place and the row's own words in it, as the form is far above
    expect(scrolled.mock.contexts.at(-1)).toBe(deutung());
    const section = document.querySelector(".row-interpretation");
    expect(section?.querySelector("[data-test=row-interpretation-place]")?.textContent).toBe(place());
    const words = section?.querySelector("[data-test=row-interpretation-row]");
    expect(words?.textContent).toContain("Aussage s2");
    expect(deutung()?.getAttribute("aria-describedby")).toBe(words?.id);
  });

  it("goes on from a title and to one, and lets the place go with a row chosen otherwise", async () => {
    const asked = answering(row("node", "b", 1, 2));
    await open("/dokumente/d1/baum?zeile=node:a");
    await press(next("unreviewed"));

    expect(asked.mock.calls).toEqual([["d1", "unreviewed", "a"]]);
    expect(zeile()).toBe("node:b");
    await placed(t("interpretation.way.place.unreviewed", { position: 1, total: 2 }));
    expect(document.querySelector("[data-test=row-interpretation-row]")?.textContent).toContain("Linsen");
    document.querySelector<HTMLElement>("[data-key='node:a']")?.click();
    await flushPromises();
    expect(place()).toBe("");
    expect(document.querySelector("[data-test=row-interpretation-place]")).toBeNull();
    expect(document.activeElement).not.toBe(deutung());
  });

  it("does not start over at the end by itself, but offers it, and arrives at the row it stands at too", async () => {
    const asked = answering(none(1), row("statement", "s2", 1, 1));
    await open("/dokumente/d1/baum?zeile=statement:s2");

    await press(next("unreviewed"));

    expect(zeile()).toBe("statement:s2");
    expect(said()).toBe(t("interpretation.way.end", { count: 1 }));
    expect(document.activeElement).toBe(button(t("interpretation.way.again")));

    await press(t("interpretation.way.again"));
    expect(asked.mock.calls).toEqual([
      ["d1", "unreviewed", "s2"],
      ["d1", "unreviewed", null],
    ]);
    await placed(t("interpretation.way.place.unreviewed", { position: 1, total: 1 }));
    expect(document.activeElement).toBe(deutung());
  });

  it("says that all are reviewed once the last one is, the keyboard staying where it decided", async () => {
    answering(none(3), none(0));
    vi.spyOn(api, "reviewInterpretation").mockResolvedValue({ revisions: [] });
    await open("/dokumente/d1/baum?zeile=statement:s2");
    const confirm = () =>
      [...document.querySelectorAll<HTMLButtonElement>(".row-interpretation button")].find(
        (one) => one.textContent?.trim() === statusWord(statusIri("confirmed")),
      );

    confirm()?.focus();
    confirm()?.click();
    await flushPromises();
    expect(said()).toBe(""); // three are left elsewhere

    confirm()?.click();
    await flushPromises();
    expect(said()).toBe(t("interpretation.way.done.unreviewed"));
    expect(document.activeElement).toBe(confirm());
  });

  it("says that nothing is left where nothing is, without an offer to start over", async () => {
    answering(none(0));
    await open("/dokumente/d1/baum?zeile=node:a");

    await press(next("unreviewed"));

    expect(said()).toBe(t("interpretation.way.done.unreviewed"));
    expect(document.activeElement).toBe(button(next("unreviewed")));
  });

  it("asks before a draft goes with it; stayed with, no row is taken for one arrived at", async () => {
    answering(row("statement", "s2", 1, 2));
    await open("/dokumente/d1/baum?zeile=statement:s1");
    await shown?.get(".row-panel textarea").setValue("Neu.");
    await press(next("unreviewed"));

    expect(document.querySelector("[role=dialog]")).not.toBeNull();
    await press(t("documents.tree.leave.cancel"));
    expect(zeile()).toBe("statement:s1");
    expect(wayStep.value).toBeNull();
  });

  it("goes nowhere where another row was chosen while it asked", async () => {
    const answer = deferred<NextRow>();
    vi.spyOn(api, "getNextInterpretation").mockReturnValue(answer.promise);
    await open("/dokumente/d1/baum?zeile=statement:s1");
    await press(next("unreviewed"));
    document.querySelector<HTMLElement>("[data-key='node:a']")?.click();
    await flushPromises();

    answer.resolve(row("statement", "s2", 1, 2));
    await flushPromises();

    expect(zeile()).toBe("node:a");
  });

  it("says why it did not go on, and is there to press again", async () => {
    vi.spyOn(api, "getNextInterpretation").mockRejectedValue(new ApiError("server", 403, "file_hidden"));
    await open("/dokumente/d1/baum?zeile=statement:s1");

    await press(next("unreviewed"));

    const alert = document.querySelector(".interpretation-next [role=alert]");
    expect(alert?.textContent).toContain(t("interpretation.way.failed"));
    expect(alert?.textContent).toContain(refusalText("file_hidden"));
    expect(document.activeElement).toBe(button(next("unreviewed")));
  });

  it("names a row the status filter hides as hidden, with the way to show it", async () => {
    answering(row("statement", "s2", 1, 2));
    await open("/dokumente/d1/baum?zeile=statement:s1");
    button(t("documents.tree.filter.option", { label: statusWord(statusIri("rejected")), nodes: 0, statements: 0 })).click();
    await flushPromises();
    expect(document.querySelector("[role=treeitem]")).toBeNull();

    await press(next("unreviewed"));

    const where = t("interpretation.way.place.unreviewed", { position: 1, total: 2 });
    const show = t("interpretation.way.unfilter", { all: t("documents.tree.filter.all") });
    await placed(`${where}. ${t("documents.tree.jump.rowFiltered")} ${show}`);
    expect(document.activeElement).toBe(deutung());
  });
});

describe("the way where others change the tree meanwhile", () => {
  /** The tree as it is read first, and as it is from then on. */
  function changing(now: Tree["nodes"]) {
    return vi.spyOn(api, "getTree").mockResolvedValueOnce(tree_(NODES)).mockImplementation(() => Promise.resolve(tree_(now)));
  }
  const without = [node_("a", { children: [node_("b", { statements: [statement_("s2")] })] })];
  const added = [node_("a", { statements: [statement_("s1"), statement_("s3", { position: 2 })] })];

  it("reads the tree again where the row it goes on from is gone, and offers to begin anew", async () => {
    const read = changing(without);
    const asked = vi
      .spyOn(api, "getNextInterpretation")
      .mockRejectedValueOnce(new ApiError("server", 404, "no_statement"))
      .mockResolvedValueOnce(row("statement", "s2", 1, 1));
    await open("/dokumente/d1/baum?zeile=statement:s1");

    await press(next("unreviewed"));

    expect(read).toHaveBeenCalledTimes(2);
    expect(zeile()).toBeUndefined();
    const status = document.querySelector(".row-panel__status")?.textContent;
    expect(status).toBe(t("interpretation.way.gone", { next: next("unreviewed") }));
    expect(document.activeElement).toBe(heading());

    await press(next("unreviewed"));
    expect(asked.mock.lastCall).toEqual(["d1", "unreviewed", null]);
    expect(zeile()).toBe("statement:s2");
    expect(document.activeElement).toBe(deutung());
  });

  it("reads the tree again for a row it does not hold yet, and arrives there", async () => {
    const read = changing(added);
    answering(row("statement", "s3", 2, 2));
    await open("/dokumente/d1/baum?zeile=statement:s1");

    await press(next("unreviewed"));

    expect(read).toHaveBeenCalledTimes(2);
    expect(heading()?.textContent).toContain(t("documents.tree.detail.statement"));
    expect(document.querySelector("[data-key='statement:s3']")?.getAttribute("aria-selected")).toBe("true");
    await placed(t("interpretation.way.place.unreviewed", { position: 2, total: 2 }));
    expect(document.activeElement).toBe(deutung());
  });

  it("says that the next row is gone where the tree read again does not hold it either", async () => {
    changing(NODES);
    answering(row("statement", "s3", 2, 2));
    await open("/dokumente/d1/baum?zeile=statement:s1");

    await press(next("unreviewed"));

    expect(document.querySelector("[data-test=tree-status]")?.textContent).toBe(t("documents.tree.notHeld"));
    expect(zeile()).toBeUndefined();
    expect(document.activeElement).toBe(heading());
    expect(button(next("unreviewed"))).toBeTruthy();
  });

  it("says that the tree was not read again, and arrives once it is", async () => {
    vi.spyOn(api, "getTree")
      .mockResolvedValueOnce(tree_(NODES))
      .mockRejectedValueOnce(new ApiError("network", 0))
      .mockResolvedValueOnce(tree_(added));
    answering(row("statement", "s3", 2, 2));
    await open("/dokumente/d1/baum?zeile=statement:s1");

    await press(next("unreviewed"));
    expect(document.querySelector("[data-test=tree-status]")?.textContent).toBe("");
    expect(document.body.textContent).toContain(t("documents.tree.loadFailed"));

    await press(t("states.retry"));
    expect(zeile()).toBe("statement:s3");
    await placed(t("interpretation.way.place.unreviewed", { position: 2, total: 2 }));
  });
});

describe("that nothing is left", () => {
  /** The words of the statement's one decomposition as it stands. */
  function reads(changes: Parameters<typeof decompositionOf>[1], after = changes) {
    const answer = (one: typeof changes) => readOf({ decompositions: [decompositionOf("z1", { links: [], ...one })] });
    vi.mocked(api.getStatementInterpretation).mockResolvedValueOnce(answer(changes)).mockImplementation(() => Promise.resolve(answer(after)));
  }

  it("is said once the last open statement is rejected itself", async () => {
    const asked = answering(none(0));
    reads({}, { applies: false });
    vi.spyOn(api, "setReview").mockResolvedValue({ revisions: [{ id: "s1", revision: 2 }], nodes: [] });
    await open("/dokumente/d1/baum?zeile=statement:s1");

    const toggles = [...document.querySelectorAll<HTMLButtonElement>(".row-panel button[aria-pressed]")];
    toggles.find((one) => one.textContent?.trim() === statusWord(statusIri("rejected")))?.click();
    await settled();

    expect(asked.mock.calls).toEqual([["d1", "unreviewed", "s1"]]);
    expect(said()).toBe(t("interpretation.way.done.unreviewed"));
  });

  async function reworded(): Promise<void> {
    vi.spyOn(api, "editStatement").mockImplementation((id) => Promise.resolve(statement_(id, { revision: 2 })));
    await shown?.get(".row-panel textarea").setValue("Kurz.");
    await press(t("documents.tree.form.save"));
  }

  it("is said once the last one left out is shortened", async () => {
    const asked = answering(row("statement", "s2", 1, 1), none(0));
    vi.mocked(api.getStatementInterpretation).mockImplementation((_, id) => Promise.resolve(readOf({ statement_id: id, decompositions: [] })));
    await open("/dokumente/d1/baum?zeile=statement:s1");
    wayStep.value = { documentId: "d1", kind: "held", key: "statement:s1", position: 1, total: 1 };
    await settled();
    await press(next("held"));

    await reworded();

    expect(asked.mock.lastCall).toEqual(["d1", "held", "s2"]);
    expect(said()).toBe(t("interpretation.way.done.held"));

    await reworded(); // through with the way: said once
    expect(asked).toHaveBeenCalledTimes(2);
  });

  it("is not said, nor asked, as a row is saved that had nothing open", async () => {
    const asked = answering();
    reads({ review_status: statusIri("confirmed") });
    await open("/dokumente/d1/baum?zeile=statement:s1");

    await reworded();

    expect(asked).not.toHaveBeenCalled();
    expect(said()).toBe("");
  });
});

describe("the way there from the document's page", () => {
  it("leads from each kind of count to its first row, and goes on in that kind", async () => {
    vi.mocked(api.getInterpretation).mockImplementation(() =>
      Promise.resolve(interpretationOf({ statements: { unreviewed: 3, stale: 1, cut: 1, too_long: 1 }, titles: { unreviewed: 2 } })),
    );
    vi.mocked(api.getStatementInterpretation).mockImplementation((_, id) =>
      Promise.resolve(readOf({ statement_id: id, decompositions: [decompositionOf("z1", { stale: true })] })),
    );
    vi.spyOn(api, "getRuns").mockResolvedValue([]);
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("offline"))); // the page's other sections
    const asked = answering(row("statement", "s2", 1, 1), none(0));
    await open("/dokumente/d1");
    // one each, though titles and statements, and what was left out for one reason or another, are lines of their own
    const ways = [...document.querySelectorAll("[data-test=interpretation-counts] button")].map((one) => one.textContent?.trim());
    expect(ways).toEqual([next("unreviewed"), next("stale"), next("held")]);

    let heard: string | null | undefined;
    const listen = async (): Promise<void> => {
      if (heard !== undefined || !document.querySelector("[data-test=jump-status]")) return;
      heard = null;
      for (let turn = 0; turn < 50; turn++) await Promise.resolve(); // the end of the task it came in
      heard = place();
    };
    const watching = new MutationObserver(() => void listen());
    watching.observe(document.body, { childList: true, subtree: true });

    await press(next("stale"));
    watching.disconnect();

    expect(router.currentRoute.value.name).toBe("documentTree");
    expect(zeile()).toBe("statement:s2");
    expect(document.activeElement).toBe(deutung());
    await placed(t("interpretation.way.place.stale", { position: 1, total: 1 }));
    expect(heard).toBe(""); // the region came empty, so that what it says after is read out

    await press(next("stale"));
    expect(asked.mock.calls).toEqual([
      ["d1", "stale", null],
      ["d1", "stale", "s2"],
    ]);
    // that kind is through: the panel offers what is left to review
    expect(said()).toBe(t("interpretation.way.done.stale"));
    expect(button(next("unreviewed"))).toBeTruthy();
  });

  it("leaves the row alone when its address is opened again later", async () => {
    answering(row("statement", "s2", 1, 1));
    await open("/dokumente/d1/baum?zeile=statement:s1");
    await press(next("unreviewed"));
    shown?.unmount();

    await router.push("/dokumente/d1/baum");
    await open("/dokumente/d1/baum?zeile=statement:s2");

    expect(place()).toBe("");
    expect(document.activeElement).not.toBe(deutung());
    expect(document.querySelector("[data-test=row-interpretation-place]")).toBeNull();
  });
});

describe("accessibility", () => {
  // jsdom lays nothing out: at 320 px the button and what is said beside it stand one under the other
  it("lets what is said wrap under the button on a narrow screen", () => {
    const styles = stylesOf(readFileSync(join(SRC, "components", "InterpretationNext.vue"), "utf8"));
    expect(cssRules(styles).find(({ selectors }) => selectors.includes(".interpretation-next"))?.body).toMatch(/flex-wrap:\s*wrap/);
  });

  it("has none at the row arrived at, nor at the end", async () => {
    answering(row("statement", "s2", 1, 1), none(1));
    await open("/dokumente/d1/baum?zeile=statement:s1");
    await press(next("unreviewed"));
    await press(next("unreviewed"));

    const found = await violations(document.body.innerHTML);

    expect(found, describeViolations(found)).toEqual([]);
  });
});
