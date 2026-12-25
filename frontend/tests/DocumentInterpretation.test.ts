import { flushPromises, mount, RouterLinkStub, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type Interpretation, type InterpretationStep, type Job } from "@/api";
import DocumentInterpretation from "@/components/DocumentInterpretation.vue";
import { momentFormat, t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";
import { refusalText } from "@/refusals";

import { describeViolations, violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { interpretationOf } from "./interpretationFixtures";
import { deferred, job } from "./registerEntries";

let shown: VueWrapper | null = null;

function stepOf(changes: Partial<InterpretationStep> = {}): InterpretationStep {
  return { kind: "interpret.run", status: "queued", error_code: null, job_id: "j1", created_at: "2026-12-24T10:00:00Z", ...changes };
}

/** Each reading a fresh answer, the last one again once they are through. */
function reading(...answers: Parameters<typeof interpretationOf>[0][]) {
  let at = 0;
  return vi.spyOn(api, "getInterpretation").mockImplementation(() => {
    const now = answers[Math.min(at++, answers.length - 1)];
    return Promise.resolve(structuredClone(interpretationOf(now)));
  });
}

async function open(changes: Parameters<typeof documentOf>[0] = {}): Promise<VueWrapper> {
  shown = mount(DocumentInterpretation, {
    props: { document: documentOf(changes), refresh: 0 },
    global: { stubs: { RouterLink: RouterLinkStub } },
    attachTo: document.body,
  });
  await flushPromises();
  return shown;
}

const start = (wrapper: VueWrapper) => wrapper.find<HTMLElement>("[data-test=interpretation-start]");
const said = (wrapper: VueWrapper) => wrapper.get("[data-test=interpretation-status]").text();
const counted = (wrapper: VueWrapper) => wrapper.findAll("[data-test=interpretation-counts] li").map((one) => one.get("[data-test=count]").text());
const running = (id: string, kind: string): Job => ({ ...job("running"), id, kind });

beforeEach(() => {
  vi.restoreAllMocks();
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
  document.body.innerHTML = "";
});

describe("a document's interpretation", () => {
  it("offers no start where the interpretation is locked", async () => {
    reading({ enabled: false, closed: "interpretation_locked", statements: { due: 12 } });
    const wrapper = await open();

    expect(wrapper.findAll("button")).toHaveLength(0);
    expect(wrapper.get("[data-test=interpretation-closed]").text()).toBe(refusalText("interpretation_locked"));
    // what a next run would do says nothing where there is none
    expect(counted(wrapper)).toEqual([]);
    vi.useRealTimers(); // axe waits by them
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it.each(["not_checked", "not_interpretable"] as const)("says why it cannot start: %s", async (closed) => {
    reading({ closed });
    const wrapper = await open();

    expect(start(wrapper).exists()).toBe(false);
    expect(wrapper.text()).toContain(refusalText(closed));
  });

  it("offers no start to who did not make the document, and says who may", async () => {
    reading({ statements: { due: 3 } });
    const wrapper = await open({ own: false });

    expect(start(wrapper).exists()).toBe(false);
    expect(wrapper.text()).toContain(t("interpretation.notOwn"));
  });

  it("may be started of a frozen document: it lies beside it", async () => {
    reading({ statements: { due: 3 } });

    expect(start(await open({ frozen_at: "2026-12-01T10:00:00Z" })).text()).toBe(t("interpretation.start"));
  });

  it("shows the step that waits", async () => {
    reading({ step: stepOf({ kind: "embed.run", created_at: "2026-12-24T10:00:00Z" }), statements: { decomposed: 3 } });
    vi.spyOn(api, "getJob").mockImplementation(() => Promise.resolve({ ...job("queued"), kind: "embed.run" }));
    const wrapper = await open();
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    const shownJob = wrapper.get(".job");
    expect(shownJob.get(".job__label").text()).toBe(t("interpretation.steps.embed"));
    expect(shownJob.get(".status-badge").text()).toBe(t("jobs.status.queued"));
    expect(shownJob.get("[data-test=job-cancel]").text()).toBe(t("jobs.cancel.button"));
    expect(start(wrapper).exists()).toBe(false);
    vi.useRealTimers(); // axe waits by them
    const found = await violations(wrapper.html());
    expect(found, describeViolations(found)).toEqual([]);
  });

  it("says of a step waiting long what it may be waiting for, until it runs", async () => {
    const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
    const waits = t("interpretation.waitsLong");
    reading({ step: stepOf({ kind: "embed.run", created_at: ago(10) }) });
    const jobs = vi.spyOn(api, "getJob").mockImplementation(() => Promise.resolve({ ...job("queued"), kind: "embed.run", created_at: ago(10) }));
    const wrapper = await open();
    expect(wrapper.text()).toContain(waits);
    jobs.mockImplementation(() => Promise.resolve({ ...job("running"), kind: "embed.run", created_at: ago(10) }));
    await vi.advanceTimersByTimeAsync(10_000);
    await flushPromises();
    expect(wrapper.text()).not.toContain(waits);
    wrapper.unmount();

    // another's, asked after: the page stands open while it goes on waiting
    reading({ step: stepOf({ job_id: null, created_at: ago(1) }) }, { step: stepOf({ job_id: null, created_at: ago(6) }) });
    const other = await open({ own: false });
    expect(other.text()).not.toContain(waits);
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    expect(other.text()).toContain(waits);
  });

  it("says nothing of a wait where a step waits for its next try", async () => {
    const long = new Date(Date.now() - 3_600_000).toISOString();
    reading({ step: stepOf({ created_at: long }) });
    vi.spyOn(api, "getJob").mockImplementation(() => Promise.resolve({ ...job("queued"), attempts: 1, created_at: long }));
    const wrapper = await open();
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(wrapper.text()).not.toContain(t("interpretation.waitsLong"));
  });

  it("goes on to the next step as one ends, and stops asking once nothing is open", async () => {
    const read = reading(
      { step: stepOf() },
      { step: stepOf({ kind: "interpret.link", job_id: "j2" }) },
      { step: stepOf({ kind: "interpret.link", job_id: "j2", status: "done" }), statements: { decomposed: 4 } },
    );
    const asked = vi.spyOn(api, "getJob").mockImplementation((id) => Promise.resolve({ ...job("done"), id }));
    const wrapper = await open();

    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    expect(wrapper.get(".job__label").text()).toBe(t("interpretation.steps.link"));
    expect(said(wrapper)).toContain(t("interpretation.steps.link"));

    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    expect(wrapper.find(".job").exists()).toBe(false);
    // the chain is through: its last step's name would say nothing
    expect(wrapper.text()).toContain(t("interpretation.finished"));
    expect(wrapper.text()).not.toContain(t("interpretation.steps.link"));
    expect(said(wrapper)).toBe(t("interpretation.finished"));
    expect(counted(wrapper)).toHaveLength(1);

    await vi.advanceTimersByTimeAsync(60_000);
    expect(asked).toHaveBeenCalledTimes(2);
    expect(read).toHaveBeenCalledTimes(3);
  });

  it.each([true, false])("takes the keyboard to the heading as a step ends only where it was in the section: %s", async (inside) => {
    reading({ step: stepOf() }, { step: stepOf({ status: "done" }), statements: { decomposed: 4 } });
    let answer = job("running");
    vi.spyOn(api, "getJob").mockImplementation(() => Promise.resolve({ ...answer }));
    const wrapper = await open();
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    if (inside) wrapper.get<HTMLElement>("[data-test=job-cancel]").element.focus();

    answer = job("done");
    await vi.advanceTimersByTimeAsync(2000);
    await flushPromises();

    expect(wrapper.find(".job").exists()).toBe(false);
    expect(document.activeElement).toBe(inside ? wrapper.get("h2").element : document.body);
  });

  it("names no next step where the state was not read again after one ended", async () => {
    vi.spyOn(api, "getInterpretation")
      .mockResolvedValueOnce(interpretationOf({ step: stepOf() }))
      .mockRejectedValue(new ApiError("network", 0));
    vi.spyOn(api, "getJob").mockImplementation(() => Promise.resolve({ ...job("done"), kind: "interpret.run" }));
    const wrapper = await open();

    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(said(wrapper)).toBe(t("interpretation.stepState", { step: t("interpretation.steps.run"), status: t("jobs.status.done") }));
    expect(wrapper.text()).toContain(t("interpretation.loadFailed"));
  });

  it("asks after a step another follows, without a cancel, until it ended or the page is left", async () => {
    const read = reading(
      { step: stepOf({ status: "running", job_id: null }) },
      { step: stepOf({ status: "running", job_id: null }) },
      { step: stepOf({ status: "failed", job_id: null, error_code: "model_unanswered" }) },
    );
    const wrapper = await open({ own: false });
    expect(wrapper.text()).toContain(t("interpretation.stepState", { step: t("interpretation.steps.run"), status: t("jobs.status.running") }));
    expect(wrapper.find("[data-test=job-cancel]").exists()).toBe(false);

    await vi.advanceTimersByTimeAsync(3000);
    await flushPromises();
    expect(read).toHaveBeenCalledTimes(3);
    expect(wrapper.text()).toContain(jobFailureText("model_unanswered"));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(read).toHaveBeenCalledTimes(3);

    wrapper.unmount();
    const again = reading({ step: stepOf({ status: "running", job_id: null }) });
    again.mockClear();
    (await open({ own: false })).unmount();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(again).toHaveBeenCalledTimes(1);
    shown = null;
  });

  it("stops asking once it is refused for good, and goes on after a retry that brings it", async () => {
    const going = () => Promise.resolve(interpretationOf({ step: stepOf({ status: "running", job_id: null }) }));
    const read = vi.spyOn(api, "getInterpretation").mockImplementationOnce(going).mockRejectedValue(new ApiError("server", 404, "no_document"));
    const wrapper = await open({ own: false });

    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    const asked = read.mock.calls.length;
    expect(wrapper.text()).not.toContain(t("interpretation.following"));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(read).toHaveBeenCalledTimes(asked);

    read.mockImplementation(going);
    await wrapper.findAll("button").find((one) => one.text() === t("states.retry"))?.trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1000);
    expect(read).toHaveBeenCalledTimes(asked + 2);
  });

  it("starts it, follows the step and keeps the keyboard in the section", async () => {
    reading({ statements: { due: 3 } }, { step: stepOf({ status: "running" }), statements: { due: 3 } });
    const begun = vi.spyOn(api, "startInterpretation").mockResolvedValue(running("j1", "interpret.run"));
    const wrapper = await open();

    start(wrapper).element.focus();
    await start(wrapper).trigger("click");
    await flushPromises();

    expect(begun).toHaveBeenCalledWith("d1");
    expect(wrapper.get(".job__label").text()).toBe(t("interpretation.steps.run"));
    expect(said(wrapper)).toBe(t("interpretation.started"));
    expect(document.activeElement).toBe(wrapper.get("h2").element);
  });

  it("asks for one start however often the button is pressed", async () => {
    reading({ statements: { due: 3 } });
    const answer = deferred<Job>();
    const begun = vi.spyOn(api, "startInterpretation").mockReturnValue(answer.promise);
    const wrapper = await open();

    await start(wrapper).trigger("click");
    await start(wrapper).trigger("click");

    expect(begun).toHaveBeenCalledTimes(1);
    expect(start(wrapper).attributes("aria-disabled")).toBe("true");
  });

  it.each(["no_budget", "too_many_starts"])("says why a start was refused: %s", async (code) => {
    reading({ statements: { due: 3 } });
    vi.spyOn(api, "startInterpretation").mockRejectedValue(new ApiError("server", 409, code));
    const wrapper = await open();

    await start(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText(code));
    expect(start(wrapper).exists()).toBe(true);
  });

  it("does not say the interpretation failed to start where no answer came", async () => {
    reading({ statements: { due: 3 } });
    vi.spyOn(api, "startInterpretation").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open();

    await start(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toBe(t("states.startUnknown"));
  });

  it("shows the step that runs where the answer to its start was lost", async () => {
    reading({ statements: { due: 3 } }, { step: stepOf({ status: "running" }), statements: { due: 3 } });
    vi.spyOn(api, "startInterpretation").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open();

    start(wrapper).element.focus();
    await start(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.findComponent({ name: "JobProgress" }).props("jobId")).toBe("j1");
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(said(wrapper)).toContain(t("jobs.status.running"));
    expect(document.activeElement).toBe(wrapper.get("h2").element);
  });

  it("keeps what it said of a lost start where the state cannot be read again either", async () => {
    reading({ statements: { due: 3 } });
    vi.spyOn(api, "startInterpretation").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open();
    const again = vi.mocked(api.getInterpretation).mockClear().mockRejectedValue(new ApiError("network", 0));

    await start(wrapper).trigger("click");
    await flushPromises();

    expect(again).toHaveBeenCalledTimes(1);
    expect(wrapper.get("[role=alert]").text()).toBe(t("states.startUnknown"));
    expect(start(wrapper).exists()).toBe(true);
  });

  it("reads it again where a start is refused for how the document stands by now", async () => {
    reading({ statements: { due: 3 } }, { closed: "not_checked", statements: { due: 3 } });
    vi.spyOn(api, "startInterpretation").mockRejectedValue(new ApiError("server", 409, "not_checked"));
    const wrapper = await open();

    start(wrapper).element.focus();
    await start(wrapper).trigger("click");
    await flushPromises();

    expect(start(wrapper).exists()).toBe(false);
    expect(wrapper.text()).toContain(refusalText("not_checked"));
    expect(document.activeElement).toBe(wrapper.get("h2").element);
  });
});

describe("what the page is told of", () => {
  const LINK = { kind: "interpret.link", status: "running" } as const;
  const ended = (wrapper: VueWrapper) => (wrapper.emitted("ended") ?? []).length;
  let refresh = 0;
  const again = async (wrapper: VueWrapper) => {
    await wrapper.setProps({ refresh: ++refresh });
    await flushPromises();
  };
  beforeEach(() => {
    refresh = 0;
    vi.spyOn(api, "getJob").mockImplementation(() => new Promise(() => {}));
  });

  it("is a step that ended, by the state read: the last one, or one the next has followed", async () => {
    reading(
      { step: stepOf(LINK) },
      { step: stepOf({ kind: "embed.run", status: "queued", created_at: "2026-12-24T10:05:00Z" }) },
      { step: stepOf({ kind: "embed.run", status: "running", created_at: "2026-12-24T10:05:00Z" }) },
      { step: stepOf({ kind: "embed.run", status: "failed", created_at: "2026-12-24T10:05:00Z" }) },
      { step: stepOf({ kind: "embed.run", status: "failed", created_at: "2026-12-24T10:05:00Z" }) },
    );
    const wrapper = await open();
    const told = [ended(wrapper)];
    for (let reads = 0; reads < 4; reads += 1) {
      await again(wrapper);
      told.push(ended(wrapper));
    }

    expect(told).toEqual([0, 1, 1, 2, 2]);
  });

  it("is a run begun and ended between two readings, not one begun", async () => {
    reading({ step: null }, { step: stepOf({ status: "queued" }) }, { step: stepOf({ status: "done" }) }, { step: stepOf({ status: "done", created_at: "2026-12-25T10:00:00Z" }) });
    const wrapper = await open();
    const told: number[] = [];
    for (let reads = 0; reads < 3; reads += 1) {
      await again(wrapper);
      told.push(ended(wrapper));
    }

    expect(told).toEqual([0, 1, 2]);
  });
});

describe("how the statements stand", () => {
  const counts = (key: string, count: number) => t(`interpretation.counts.${key}`, { count });

  it("is said with what to do about it, each count that is not zero", async () => {
    const statements = { decomposed: 40, unreviewed: 30, due: 5, too_long: 4, stale: 1, cut: 2, unformed: 3 };
    reading({ statements, titles: { unreviewed: 6, stale: 1 } });
    const wrapper = await open();

    expect(counted(wrapper)).toEqual([
      counts("decomposed", 40),
      counts("unreviewed", 30),
      counts("titlesUnreviewed", 6),
      counts("due", 5),
      counts("stale", 1),
      counts("titlesStale", 1),
      counts("too_long", 4),
      counts("cut", 2),
      counts("unformed", 3),
    ]);
    expect(counts("stale", 1)).toMatch(/^1 Aussage wurde geändert, .* Konzepten zugeordnet/);
    expect(start(wrapper).text()).toBe(t("interpretation.resume"));
  });

  it("says of statements in a document never interpreted no more than that they are not decomposed", async () => {
    reading({ statements: { due: 6 } });

    expect(counted(await open())).toEqual(["6 Aussagen sind noch nicht zerlegt."]);
  });

  it("names what is outdated of a title or of several", () => {
    expect(counts("titlesStale", 1)).toContain("die Zuordnung ist überholt");
    expect(counts("titlesStale", 2)).toContain("die Zuordnungen sind überholt");
  });

  it("names what the last runs left open, of a run that ended", async () => {
    const run = { started_at: "2026-12-24T10:00:00Z", finished_at: "2026-12-24T10:05:00Z", outcome: "done" };
    const runs: Interpretation["runs"] = [
      { ...run, part: "decompose", counts: { decomposed: 4, unanswered: 2, too_long: 9, cut: 9 } },
      { ...run, part: "link", counts: { linked: 4, unanswered: 1, cut: 1, unformed: 1, held: 2 } },
    ];
    reading({ statements: { due: 3 }, runs });
    expect(counted(await open())).toEqual([
      counts("due", 3),
      counts("unanswered", 2),
      counts("linkUnanswered", 1),
      counts("linkHeld", 4),
    ]);
    shown?.unmount();

    reading({ statements: { due: 3 }, runs: runs.map((one) => ({ ...one, outcome: null, finished_at: null })) });
    expect(counted(await open())).toEqual([counts("due", 3)]);
  });

  const DONE = { step: stepOf({ kind: "interpret.link", status: "done" }), statements: { decomposed: 4 } } as const;
  const linkRun = (changes: Partial<Interpretation["runs"][0]> = {}): Interpretation["runs"][0] => ({
    part: "link",
    outcome: "done",
    started_at: "2026-12-24T10:06:00Z",
    finished_at: "2026-12-24T10:09:00Z",
    counts: { linked: 4 },
    ...changes,
  });

  it("says when it was done, by the run that ended last", async () => {
    const decompose = linkRun({ part: "decompose", finished_at: "2026-12-23T10:05:00Z" });
    reading({ ...DONE, step: stepOf({ kind: "embed.run", status: "done" }), runs: [decompose, linkRun()] });
    const text = (await open()).text();

    expect(text).toContain(t("interpretation.finishedAt", { moment: momentFormat.format(new Date("2026-12-24T10:09:00Z")) }));
    expect(text).not.toContain(t("interpretation.steps.embed"));
  });

  it.each(["failed", "cancelled"] as const)("names the step that ended the interpretation: %s", async (ended) => {
    reading({ ...DONE, step: stepOf({ kind: "embed.run", status: ended, error_code: ended === "failed" ? "model_unanswered" : null }) });

    expect((await open()).text()).toContain(t("interpretation.stepState", { step: t("interpretation.steps.embed"), status: t(`jobs.status.${ended}`) }));
  });

  // the status does not tell what waits at the links: the start is there whatever the last runs say
  it.each<[string, Partial<Interpretation["statements"]>, Record<string, number>]>([
    ["a person chose another content, whose competency is still to be made", {}, { linked: 4 }],
    ["a decomposition or a concept was taken back", { unreviewed: 1 }, { linked: 4 }],
    ["texts are held that another model may answer", {}, { linked: 3, held: 1 }],
  ])("keeps the start though no statement is due, of a frozen document too: %s", async (_, statements, counts) => {
    reading({ ...DONE, statements: { ...DONE.statements, ...statements }, runs: [linkRun({ counts })] });
    const wrapper = await open({ frozen_at: "2026-12-23T10:00:00Z" });

    expect(start(wrapper).exists()).toBe(true);
    expect(wrapper.text()).toContain(t("interpretation.nothingDue"));
    expect(t("interpretation.nothingDue")).toContain("kostet er nichts");
  });

  it("counts statements too long as nothing to do", async () => {
    reading({ ...DONE, statements: { decomposed: 4, too_long: 2 }, runs: [linkRun()] });
    const wrapper = await open();

    expect(counted(wrapper)).toEqual([counts("decomposed", 4), counts("too_long", 2)]);
    expect(wrapper.text()).toContain(t("interpretation.nothingDue"));
  });

  it("does not send anybody to a place that is not there, nor promises a run on a locked server", async () => {
    reading({ closed: "interpretation_locked", statements: { cut: 1, stale: 1, too_long: 1 } });
    const text = (await open()).text();

    expect(text).not.toContain("aufteil");
    expect(text).not.toContain("Der nächste Lauf");
    expect(text).toContain("Entwurfskopie");
    expect(text).toContain("Ein neuer Lauf würde es ersetzen");
  });

  it("says that there is none yet", async () => {
    reading({});

    expect((await open()).text()).toContain(t("interpretation.none"));
  });
});

describe("the section's states", () => {
  it("says that it loads, then that it failed, and brings it with a retry", async () => {
    const answer = deferred<Interpretation>();
    const read = vi.spyOn(api, "getInterpretation").mockReturnValueOnce(answer.promise);
    const wrapper = await open();
    expect(wrapper.text()).toContain(t("interpretation.loading"));

    answer.reject(new ApiError("network", 0));
    await flushPromises();
    expect(wrapper.get("[role=alert]").text()).toContain(t("interpretation.loadFailed"));

    read.mockImplementation(() => Promise.resolve(interpretationOf({ statements: { decomposed: 2 } })));
    await wrapper.get("[role=alert] button").trigger("click");
    await flushPromises();
    expect(counted(wrapper)).toHaveLength(1);
    expect(document.activeElement).toBe(wrapper.get("h2").element);
  });

  it("only says so where the entry's content is no longer the reader's", async () => {
    vi.spyOn(api, "getInterpretation").mockRejectedValue(new ApiError("forbidden", 403, "file_hidden"));
    const wrapper = await open();

    expect(wrapper.text()).toContain(refusalText("file_hidden"));
    expect(wrapper.findAll("button")).toHaveLength(0);
  });

  it("reads again as the page's extraction moves on", async () => {
    const read = reading({ closed: "not_checked" }, { statements: { due: 7 } });
    const wrapper = await open();

    await wrapper.setProps({ refresh: 1 });
    await flushPromises();

    expect(read).toHaveBeenCalledTimes(2);
    expect(start(wrapper).exists()).toBe(true);
  });
});
