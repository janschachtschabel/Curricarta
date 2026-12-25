import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type SourceFetch } from "@/api";
import { messages, momentFormat, t } from "@/i18n/de";
import { jobFailureText } from "@/jobMessages";
import { router } from "@/router";
import SourceDetailView from "@/views/SourceDetailView.vue";

import { detail, job } from "./registerEntries";

const NOTHING: SourceFetch = { job_id: null, error_code: null, rests_until: null };
const FILE = { name: "physik.pdf", mime: "application/pdf", size: 8, sha256: "ab" };
let shown: VueWrapper | null = null;

/** The entry as an editor reads it, its fetch standing as given; null: it has its file. */
function candidate(fetch: Partial<SourceFetch> | null): api.SourceDetail {
  return fetch ? detail({ fetch: { ...NOTHING, ...fetch } }) : detail({ fetch: null, file: FILE });
}

async function open(...answers: api.SourceDetail[]): Promise<VueWrapper> {
  const read = vi.spyOn(api, "getSource").mockResolvedValue(answers[answers.length - 1]);
  for (const answer of answers.slice(0, -1)) read.mockResolvedValueOnce(answer);
  shown = mount(SourceDetailView, { props: { id: "s1" }, global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

async function press(wrapper: VueWrapper): Promise<void> {
  const button = wrapper.get<HTMLButtonElement>("[data-test=fetch-start]");
  button.element.focus();
  await button.trigger("click");
  await flushPromises();
}

const said = (wrapper: VueWrapper) => wrapper.get("[data-test=fetch-status]").text();
const listedJob = (status: api.JobStatus) => ({ ...job(status), kind: "source.fetch_listed" });

beforeEach(() => {
  vi.useFakeTimers();
  vi.restoreAllMocks();
  vi.spyOn(api, "getConversion").mockRejectedValue(new ApiError("server", 404, "no_conversion"));
  vi.spyOn(api, "listDocuments").mockResolvedValue([]);
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
});

describe("the fetch of a candidate's file", () => {
  it("offers an editor the fetch of a candidate, and says why not", async () => {
    const start = vi.spyOn(api, "startFetch").mockResolvedValue(listedJob("queued"));
    vi.spyOn(api, "getJob").mockResolvedValue({ ...listedJob("failed"), error_code: "robots_forbidden" });
    const wrapper = await open(candidate({}), candidate({ error_code: "robots_forbidden" }));
    expect(wrapper.text()).toContain(t("entryPage.fetch.intro"));
    expect(said(wrapper)).toBe("");

    await press(wrapper);

    expect(start).toHaveBeenCalledWith("s1");
    expect(said(wrapper)).toBe(t("entryPage.fetch.started"));
    // the button went; the keyboard stays in the section
    expect(document.activeElement?.id).toBe("source-fetch");

    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    const why = `${t("entryPage.fetch.failed")} ${jobFailureText("robots_forbidden")}`;
    expect(wrapper.get("[data-test=fetch-failure]").text()).toBe(why);
    expect(said(wrapper)).toBe(why);
    expect(wrapper.find("[data-test=fetch-start]").exists()).toBe(true);
  });

  it("shows the entry with its file once it has come, and keeps the keyboard's place", async () => {
    vi.spyOn(api, "startFetch").mockResolvedValue(listedJob("queued"));
    vi.spyOn(api, "getJob").mockResolvedValue(listedJob("done"));
    const wrapper = await open(candidate({}), candidate(null));
    await press(wrapper);

    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(said(wrapper)).toBe(t("entryPage.fetch.done"));
    expect(wrapper.find("[data-test=fetch-start]").exists()).toBe(false);
    expect(wrapper.find("#source-conversion").exists()).toBe(true); // what may be done with it next
    expect(document.activeElement?.id).toBe("source-fetch");
  });

  it("says from when on a host at rest may be asked again", async () => {
    const until = "2026-12-25T18:30:00Z";
    const wrapper = await open(candidate({ error_code: "host_resting", rests_until: until }));

    expect(wrapper.get("[data-test=fetch-failure]").text()).toContain(jobFailureText("host_resting"));
    expect(wrapper.get("[data-test=fetch-rests]").text()).toBe(
      t("entryPage.fetch.restsUntil", { moment: momentFormat.format(new Date(until)) }),
    );
    expect(said(wrapper)).toBe(""); // found on arrival: shown, not announced
  });

  it("follows another editor's fetch by the entry, as its job is not theirs to read", async () => {
    vi.spyOn(api, "getJob").mockRejectedValue(new ApiError("server", 404, "not_found"));
    const running = candidate({ job_id: "j1" });
    const wrapper = await open(running, running, candidate(null));
    expect(wrapper.find("[data-test=fetch-start]").exists()).toBe(false);

    await vi.advanceTimersByTimeAsync(1000); // the job is gone
    await flushPromises();
    expect(wrapper.get("[data-test=fetch-following]").text()).toBe(t("entryPage.fetch.following"));

    await vi.advanceTimersByTimeAsync(3000); // the entry, twice
    await flushPromises();
    expect(said(wrapper)).toBe(t("entryPage.fetch.done"));
  });

  it("asks for the entry again where it did not answer at the fetch's end", async () => {
    vi.spyOn(api, "getJob").mockResolvedValue(listedJob("done"));
    const wrapper = await open(candidate({ job_id: "j1" }), candidate(null));
    vi.mocked(api.getSource).mockRejectedValueOnce(new ApiError("network", 0));

    await vi.advanceTimersByTimeAsync(2000);
    await flushPromises();

    expect(said(wrapper)).toBe(t("entryPage.fetch.done"));
  });

  it("says a refused start in its own words, and the button stays", async () => {
    vi.spyOn(api, "startFetch").mockRejectedValue(new ApiError("server", 429, "too_many_imports"));
    const wrapper = await open(candidate({}));

    await press(wrapper);

    const alert = wrapper.get("[aria-labelledby=source-fetch] [role=alert]").text();
    expect(alert).toContain(t("entryPage.fetch.notStarted"));
    expect(alert).toContain(t("refusals.too_many_imports"));
    expect(document.activeElement).toBe(wrapper.get("[data-test=fetch-start]").element);
  });

  it("shows the fetch that runs where the start's answer was lost", async () => {
    vi.spyOn(api, "startFetch").mockRejectedValue(new ApiError("network", 0));
    vi.spyOn(api, "getJob").mockResolvedValue(listedJob("running"));
    const wrapper = await open(candidate({}), candidate({ job_id: "j1" }));

    await press(wrapper);

    expect(wrapper.find("[aria-labelledby=source-fetch] [role=alert]").exists()).toBe(false);
    expect(said(wrapper)).toBe(t("entryPage.fetch.started"));
    expect(wrapper.find("[data-test=fetch-start]").exists()).toBe(false);
  });

  it("shows the file another fetch brought meanwhile, where the start is refused for it", async () => {
    vi.spyOn(api, "startFetch").mockRejectedValue(new ApiError("server", 409, "has_file"));
    const wrapper = await open(candidate({}), candidate(null));

    await press(wrapper);

    expect(said(wrapper)).toBe(t("entryPage.fetch.done"));
    expect(document.activeElement?.id).toBe("source-fetch");
  });

  it.each(["url_not_allowed", "unsupported_type", "too_many_redirects"] as const)(
    "tells an editor to upload the document after %s, as a candidate's address stays",
    async (code) => {
      const wrapper = await open(candidate({ error_code: code }));

      const why = wrapper.get("[data-test=fetch-failure]").text();
      expect(why).toBe(`${t("entryPage.fetch.failed")} ${t(`entryPage.fetch.failures.${code}`)}`);
      expect(why).toContain("lade es im Register hoch");
    },
  );

  it("offers it to nobody the server tells nothing of a fetch", async () => {
    const wrapper = await open(detail());

    expect(wrapper.find("#source-fetch").exists()).toBe(false);
    expect(wrapper.get("[data-test=candidate-next]").text()).toBe(messages.entryPage.candidateNext);
  });
});
