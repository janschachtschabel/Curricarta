// The part of the page that starts and follows a run (AlignmentRun.vue), on its page.
import { flushPromises } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";

import { caseOf, jobOf, leavePage, page, proposalOf, runOf, serve } from "./alignmentFixtures";
import { button, buttonNames, press, said } from "./conceptReviewPage";
import { deferred } from "./registerEntries";

const RULE = "Nach Regeln verknüpfen";
const MODEL = "Offene Fälle dem Modell vorlegen";
type Shown = Awaited<ReturnType<typeof page>>;
const run = (wrapper: Shown) => wrapper.get("section[aria-labelledby=alignment-run]");

beforeEach(() => {
  vi.restoreAllMocks();
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
});
afterEach(() => {
  leavePage();
  vi.useRealTimers();
});

const wait = async (ms: number) => {
  await vi.advanceTimersByTimeAsync(ms);
  await flushPromises();
};

describe("the start of a run", () => {
  it("tells each source's release and dates, and which is not loaded", async () => {
    serve([]);
    const wrapper = await page();

    const sources = run(wrapper).findAll("[data-test=releases] > li").map((one) => one.text());
    expect(sources[0]).toMatch(/^Wikidata.*Fassung 2026-12-01.*01\.12\.2026.*geladen am 03\.12\.2026/);
    expect(sources[2]).toMatch(/^ESCO.*nicht geladen/);
    // nothing to link to, and named as what it is
    expect(sources[4]).toMatch(/^Wikipedia \(Einleitungen\).*nicht geladen/);
    expect(sources).toHaveLength(5);
  });

  it("keeps the model's start apart from the rule's and says it costs", async () => {
    // more cases are open than the model is still to be asked
    Object.assign(serve([caseOf("1", "Folge"), caseOf("2", "Masse"), caseOf("4", "Kraft"), proposalOf("3", "Strom")]), { due: 7, toAsk: 2 });
    const wrapper = await page();

    const model = button(run(wrapper), MODEL);
    const why = document.getElementById(model.attributes("aria-describedby") ?? "")?.textContent ?? "";
    expect(why).toContain("Token deines Kontos");
    expect(why).toContain("2 Fälle können dem Modell noch vorgelegt werden");
    // it need not fall to 0 by a run
    expect(why).toContain("bleiben nach dem Lauf übrig");
    const rule = button(run(wrapper), RULE);
    const ruleWhy = document.getElementById(rule.attributes("aria-describedby") ?? "")?.textContent ?? "";
    expect(ruleWhy).toContain("7 Abfragen");
    expect(ruleWhy).toContain("kostet nichts");
    expect(rule.element.closest("[data-test=start]")).not.toBe(model.element.closest("[data-test=start]"));

    vi.spyOn(api, "startAlignment").mockImplementation(() => Promise.resolve({ job: jobOf({ kind: "align.choose", status: "queued" }), started: true }));
    await press(run(wrapper), MODEL);
    expect(vi.mocked(api.startAlignment).mock.calls).toEqual([[true]]);
    expect(said(wrapper)).toContain("dem Modell");
  });

  it("offers the model's start only where there is a case to ask it", async () => {
    serve([caseOf("1", "Folge")]).toAsk = 0;
    const wrapper = await page();

    expect(buttonNames(run(wrapper))).toEqual([RULE]);
    expect(run(wrapper).text()).toContain(t("alignments.run.nothingToAsk"));
  });

  it("counts again where nothing was left to ask, and keeps the keyboard in the section", async () => {
    const server = serve([caseOf("1", "Folge")]);
    vi.spyOn(api, "startAlignment").mockImplementation(() => {
      server.toAsk = 0;
      return Promise.reject(new ApiError("server", 409, "nothing_to_ask"));
    });
    const wrapper = await page();

    await press(run(wrapper), MODEL);

    expect(run(wrapper).get("[role=alert]").text()).toContain(refusalText("nothing_to_ask"));
    expect(buttonNames(run(wrapper))).toEqual([RULE]);
    expect(api.getAlignmentCounts).toHaveBeenCalledTimes(2);
    expect(document.activeElement?.id).toBe("alignment-run");
  });

  it("offers no start where nothing is loaded", async () => {
    serve([], runOf({ closed: "authority_not_loaded" }));
    const wrapper = await page();

    expect(run(wrapper).text()).toContain(refusalText("authority_not_loaded"));
    expect(buttonNames(run(wrapper))).toEqual([]);
  });

  it("offers none while the interpretation is locked, and deciding goes on", async () => {
    serve([proposalOf("1", "Strom")], runOf({ enabled: false, closed: "interpretation_locked" }));
    const wrapper = await page();

    expect(run(wrapper).text()).toContain(refusalText("interpretation_locked"));
    expect(buttonNames(run(wrapper))).toEqual([]);
    expect(buttonNames(wrapper.get("article"))).toContain("Bestätigen");
  });

  it.each([
    [new ApiError("forbidden", 403, "no_budget"), "no_budget"],
    [new ApiError("server", 429, "too_many_starts"), "too_many_starts"],
  ])("says why it was refused, and keeps the button and the keyboard on it: %s", async (error, code) => {
    serve([caseOf("1", "Folge")]);
    vi.spyOn(api, "startAlignment").mockRejectedValue(error);
    const wrapper = await page();

    await press(run(wrapper), MODEL);

    expect(run(wrapper).get("[role=alert]").text()).toContain(refusalText(code));
    expect(document.activeElement).toBe(button(run(wrapper), MODEL).element);
    // no budget is no loss of the role
    expect(buttonNames(wrapper.get("article"))).toContain("Eintrag wählen");
  });

  it("sends one start, however often it is pressed", async () => {
    serve([]);
    const answer = deferred<{ job: api.AlignmentJob; started: boolean }>();
    vi.spyOn(api, "startAlignment").mockReturnValue(answer.promise);
    const wrapper = await page();

    await press(run(wrapper), RULE);
    await press(run(wrapper), RULE);
    await press(run(wrapper), MODEL);

    expect(api.startAlignment).toHaveBeenCalledTimes(1);
  });

  it("looks whether it runs where its answer was lost", async () => {
    const server = serve([]);
    vi.spyOn(api, "startAlignment").mockImplementation(() => {
      server.run = runOf({ job: jobOf({ kind: "align.choose" }) });
      return Promise.reject(new ApiError("network", 0));
    });
    const wrapper = await page();

    await press(run(wrapper), MODEL);

    expect(run(wrapper).text()).toContain("Auswahl durch das Modell");
    expect(said(wrapper)).toContain("es läuft ein Lauf (Auswahl durch das Modell)");
    expect(run(wrapper).find("[role=alert]").exists()).toBe(false);
    expect(document.activeElement?.id).toBe("alignment-run");
    server.run = runOf({ job: jobOf({ kind: "align.choose", status: "done", finished_at: "2026-12-24T09:10:00Z" }) });
    await wait(1000);
    expect(buttonNames(run(wrapper))).toEqual([RULE, MODEL]);
    expect(run(wrapper).find("[role=alert]").exists()).toBe(false);
  });

  it("does not call a start without an answer not started", async () => {
    serve([]);
    vi.spyOn(api, "startAlignment").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await page();

    await press(run(wrapper), RULE);

    expect(api.getAlignmentRun).toHaveBeenCalledTimes(2);
    expect(run(wrapper).get("[role=alert]").text()).toContain(t("alignments.run.startUnknown"));
    expect(run(wrapper).text()).not.toContain(t("alignments.run.startFailed"));
  });

  it("says where another run was open instead, of whichever kind", async () => {
    serve([]);
    vi.spyOn(api, "startAlignment").mockImplementation(() => Promise.resolve({ job: jobOf({ kind: "align.run" }), started: false }));
    const wrapper = await page();

    await press(run(wrapper), MODEL);

    expect(said(wrapper)).toContain("Es läuft schon ein Lauf (Nach Regeln verknüpfen)");
    expect(said(wrapper)).toContain("nicht gestartet");
  });
});

describe("a run under way", () => {
  it("of another editor is followed by the state alone, and its end brings list and counts anew", async () => {
    const server = serve([], runOf({ job: jobOf({ progress: { code: "align_concepts", params: { done: 12 } } }) }));
    const asked = vi.spyOn(api, "getJob");
    const wrapper = await page();
    expect(run(wrapper).text()).toContain("12 Abfragen");
    expect(buttonNames(run(wrapper))).toEqual([]);
    await wait(1000);
    expect(api.getAlignmentRun).toHaveBeenCalledTimes(2);
    expect(api.getAlignmentCounts).toHaveBeenCalledTimes(1);

    server.items = [proposalOf("1", "Strom")];
    server.run = runOf({ job: jobOf({ status: "done", finished_at: "2026-12-24T09:10:00Z" }) });
    await wait(2000);

    expect(wrapper.findAll("article")).toHaveLength(1);
    expect(api.getAlignmentCounts).toHaveBeenCalledTimes(2);
    expect(said(wrapper)).toContain("Nach Regeln verknüpfen");
    expect(asked).not.toHaveBeenCalled();
    const times = vi.mocked(api.getAlignmentRun).mock.calls.length;
    await wait(60_000);
    expect(api.getAlignmentRun).toHaveBeenCalledTimes(times);
    expect(buttonNames(run(wrapper))).toEqual([RULE, MODEL]);
  });

  it("reads the list again when another run took the place of the one followed", async () => {
    const server = serve([], runOf({ job: jobOf() }));
    const wrapper = await page();
    server.items = [proposalOf("1", "Strom")];
    server.run = runOf({ job: jobOf({ kind: "align.choose", created_at: "2026-12-24T09:30:00Z" }) });
    await wait(1000);

    expect(wrapper.findAll("article")).toHaveLength(1);
    expect(api.getAlignmentCounts).toHaveBeenCalledTimes(2);
    expect(said(wrapper)).toContain("Der vorige Lauf (Nach Regeln verknüpfen) ist zu Ende.");
    expect(said(wrapper)).toContain("Wie er ausging, ist hier nicht bekannt.");
    expect(said(wrapper)).toContain("Auswahl durch das Modell");

    // the new one is followed in its turn
    server.items = [];
    server.run = runOf({ job: jobOf({ kind: "align.choose", created_at: "2026-12-24T09:30:00Z", status: "done", finished_at: "2026-12-24T09:40:00Z" }) });
    await wait(2000);
    expect(wrapper.findAll("article")).toHaveLength(0);
    expect(api.getAlignmentCounts).toHaveBeenCalledTimes(3);
    expect(said(wrapper)).not.toContain("Der vorige Lauf");
  });

  it("is told once where the run that took its place ended as well", async () => {
    const server = serve([], runOf({ job: jobOf() }));
    const wrapper = await page();
    server.run = runOf({ job: jobOf({ created_at: "2026-12-24T09:30:00Z", status: "done", finished_at: "2026-12-24T09:30:01Z" }) });
    await wait(1000);

    expect(said(wrapper)).toContain("Der vorige Lauf");
    expect(said(wrapper)).toContain(t("jobs.status.done"));
    expect(api.getAlignmentCounts).toHaveBeenCalledTimes(2);
  });

  it("that ended while its state could not be read is told by the retry", async () => {
    const server = serve([], runOf({ job: jobOf() }));
    const wrapper = await page();
    const refusal = new ApiError("forbidden", 403, "forbidden");
    vi.mocked(api.getAlignmentRun).mockRejectedValueOnce(refusal).mockRejectedValueOnce(refusal);
    await wait(1000);
    server.items = [proposalOf("1", "Strom")];
    server.run = runOf({ job: jobOf({ status: "done", finished_at: "2026-12-24T09:10:00Z" }) });

    await press(run(wrapper), t("states.retry"));

    expect(wrapper.findAll("article")).toHaveLength(1);
    expect(said(wrapper)).toContain(t("jobs.status.done"));
  });

  it("of one's own can be cancelled, and says why it failed", async () => {
    const server = serve([], runOf({ job: jobOf({ job_id: "j1", kind: "align.choose" }) }));
    const state: api.Job = {
      id: "j1", kind: "align.choose", status: "running", progress: null, error_code: null, cancel_requested: false,
      attempts: 1, max_attempts: 3, created_at: "2026-12-24T09:00:00Z", started_at: "2026-12-24T09:00:01Z", finished_at: null,
    };
    vi.spyOn(api, "getJob").mockImplementation(() => Promise.resolve({ ...state }));
    const wrapper = await page();
    await wait(1000);
    expect(buttonNames(run(wrapper))).toEqual(["Abbrechen"]);

    state.status = "failed";
    state.error_code = "budget_exhausted";
    server.run = runOf({ job: jobOf({ job_id: "j1", kind: "align.choose", status: "failed", error_code: "budget_exhausted" }) });
    await wait(2000);

    expect(run(wrapper).text()).toContain(t("jobs.failures.budget_exhausted"));
    expect(said(wrapper)).toContain(t("jobs.failures.budget_exhausted"));
    expect(api.getAlignmentCounts).toHaveBeenCalledTimes(2);
  });

  it("of one's own, its job no longer to be read, is followed by the state", async () => {
    const server = serve([], runOf({ job: jobOf({ job_id: "j1" }) }));
    vi.spyOn(api, "getJob").mockRejectedValue(new ApiError("server", 404, "not_found"));
    const wrapper = await page();
    await wait(1000);
    expect(run(wrapper).text()).toContain(t("alignments.run.following"));
    const times = vi.mocked(api.getAlignmentRun).mock.calls.length;

    server.run = runOf({ job: jobOf({ job_id: "j1", status: "done", finished_at: "2026-12-24T09:10:00Z" }) });
    await wait(1000);

    expect(api.getAlignmentRun).toHaveBeenCalledTimes(times + 1);
    expect(api.getJob).toHaveBeenCalledTimes(1);
    expect(buttonNames(run(wrapper))).toEqual([RULE, MODEL]);
  });

  it("stops asking once the page is left", async () => {
    serve([], runOf({ job: jobOf() }));
    await page();
    leavePage();
    await wait(60_000);

    expect(api.getAlignmentRun).toHaveBeenCalledTimes(1);
  });
});

describe("the state of the runs", () => {
  it("that did not come is said, with a retry that takes the keyboard to its heading", async () => {
    serve([]);
    vi.mocked(api.getAlignmentRun).mockRejectedValueOnce(new ApiError("network", 0));
    const wrapper = await page();
    expect(run(wrapper).get("[role=alert]").text()).toContain(t("alignments.run.loadFailed"));

    await press(run(wrapper), t("states.retry"));

    expect(buttonNames(run(wrapper))).toEqual([RULE, MODEL]);
    expect(document.activeElement?.id).toBe("alignment-run");
  });

  it("shows the numbers asked for last, not those that came last", async () => {
    serve([proposalOf("1", "Strom")]);
    const early = deferred<api.AlignmentCounts[]>();
    vi.mocked(api.getAlignmentCounts).mockReturnValueOnce(early.promise);
    const wrapper = await page();
    await press(wrapper.get("article"), "Bestätigen");
    expect(run(wrapper).text()).toContain("1 Fall kann");

    early.resolve([{ system: "wikidata", due: 0, open: 9, unreviewed: 0, target_gone: 0, to_ask: 9 }]);
    await flushPromises();

    expect(run(wrapper).text()).toContain("1 Fall kann");
  });

  it("offers the starts without numbers where the counts did not come, and says so", async () => {
    serve([caseOf("1", "Folge")]);
    vi.mocked(api.getAlignmentCounts).mockRejectedValueOnce(new ApiError("network", 0));
    const wrapper = await page();
    expect(run(wrapper).text()).toContain(t("alignments.run.countsFailed"));
    expect(run(wrapper).text()).not.toContain("noch vorgelegt werden");
    expect(run(wrapper).text()).toContain("Token deines Kontos");

    await press(run(wrapper), t("states.retry"));
    // its button went with the notice
    expect(document.activeElement?.id).toBe("alignment-run");
    expect(run(wrapper).text()).toContain("1 Fall kann dem Modell noch vorgelegt werden");
    expect(run(wrapper).text()).not.toContain(t("alignments.run.countsFailed"));
  });
});
