import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError } from "@/api";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";
import { router } from "@/router";
import SourceDetailView from "@/views/SourceDetailView.vue";

import { deferred, detail } from "./registerEntries";

const FILE = { name: "startseite.html", mime: "text/html", size: 8, sha256: "ab" };
const WITH_FILE = () => detail({ fetch: null, file: FILE, file_removable: true });
const WITHOUT = () => detail({ fetch: { job_id: null, error_code: null, rests_until: null }, file_removable: false });
let shown: VueWrapper | null = null;

async function open(...answers: api.SourceDetail[]): Promise<VueWrapper> {
  const read = vi.spyOn(api, "getSource").mockResolvedValue(answers[answers.length - 1]);
  for (const answer of answers.slice(0, -1)) read.mockResolvedValueOnce(answer);
  shown = mount(SourceDetailView, { props: { id: "s1" }, global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const button = (wrapper: VueWrapper) => wrapper.get<HTMLButtonElement>("[data-test=file-remove]");
const said = (wrapper: VueWrapper) => wrapper.get("[data-test=file-status]").text();

async function ask(wrapper: VueWrapper): Promise<void> {
  button(wrapper).element.focus();
  await button(wrapper).trigger("click");
  await flushPromises();
}

async function confirm(wrapper: VueWrapper): Promise<void> {
  await wrapper.get("[data-test=confirm]").trigger("click");
  await flushPromises();
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "getConversion").mockRejectedValue(new ApiError("server", 404, "no_conversion"));
  vi.spyOn(api, "listDocuments").mockResolvedValue([]);
});

afterEach(() => {
  shown?.unmount();
  shown = null;
});

describe("taking a wrong file off a candidate", () => {
  it("asks first, says what goes, and offers the fetch anew", async () => {
    const remove = vi.spyOn(api, "removeFile").mockResolvedValue();
    const wrapper = await open(WITH_FILE(), WITHOUT());

    await ask(wrapper);
    expect(remove).not.toHaveBeenCalled();
    expect(wrapper.get("#confirm-message").text()).toBe(t("entryPage.removal.message", { name: FILE.name }));
    await confirm(wrapper);

    expect(remove).toHaveBeenCalledWith("s1");
    expect(said(wrapper)).toBe(t("entryPage.removal.done"));
    expect(wrapper.find("[data-test=file-remove]").exists()).toBe(false);
    expect(wrapper.find("#source-conversion").exists()).toBe(false);
    expect(wrapper.find("[data-test=fetch-start]").exists()).toBe(true);
    // the button went: the keyboard goes to what may be done next
    expect(document.activeElement?.id).toBe("source-fetch");
  });

  it("leaves the file where the question is answered no", async () => {
    const remove = vi.spyOn(api, "removeFile").mockResolvedValue();
    const wrapper = await open(WITH_FILE());
    await ask(wrapper);

    await wrapper.get("[data-test=cancel]").trigger("click");
    await flushPromises();

    expect(remove).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(button(wrapper).element);
  });

  it.each([
    ["has_documents", refusalText("has_documents")],
    ["job_open", t("entryPage.removal.jobOpen")],
  ])("says why the file stays: %s", async (code, words) => {
    vi.spyOn(api, "removeFile").mockRejectedValue(new ApiError("server", 409, code));
    const wrapper = await open(WITH_FILE());
    await ask(wrapper);

    await confirm(wrapper);

    const alert = wrapper.get("[data-test=file-removal] [role=alert]").text();
    expect(alert).toContain(t("entryPage.removal.failed"));
    expect(alert).toContain(words);
    expect(document.activeElement).toBe(button(wrapper).element);
  });

  it("looks at the entry where the answer was lost, or another took the file off meanwhile", async () => {
    for (const error of [new ApiError("network", 0), new ApiError("server", 409, "no_file")]) {
      vi.spyOn(api, "removeFile").mockRejectedValue(error);
      const wrapper = await open(WITH_FILE(), WITHOUT());
      await ask(wrapper);

      await confirm(wrapper);

      expect(wrapper.find("[data-test=file-removal] [role=alert]").exists()).toBe(false);
      expect(said(wrapper)).toBe(t("entryPage.removal.done"));
      wrapper.unmount();
    }
  });

  it("says that nothing is known where the entry does not answer either", async () => {
    vi.spyOn(api, "removeFile").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await open(WITH_FILE());
    vi.mocked(api.getSource).mockRejectedValue(new ApiError("network", 0));
    await ask(wrapper);

    await confirm(wrapper);

    expect(wrapper.get("[data-test=file-removal] [role=alert]").text()).toContain(t("entryPage.removal.unknown"));
  });

  it("sends it once, however often it is pressed", async () => {
    const answer = deferred<void>();
    const remove = vi.spyOn(api, "removeFile").mockReturnValue(answer.promise);
    const wrapper = await open(WITH_FILE(), WITHOUT());
    await ask(wrapper);
    await confirm(wrapper);
    expect(button(wrapper).attributes("aria-disabled")).toBe("true");

    await ask(wrapper);

    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    answer.resolve();
    await flushPromises();
    expect(remove).toHaveBeenCalledTimes(1);
  });

  it("forgets that the file had come, once it is taken off", async () => {
    // the fetch's section stays after the file came and says so: not of the file taken off
    vi.spyOn(api, "removeFile").mockResolvedValue();
    vi.spyOn(api, "startFetch").mockRejectedValue(new ApiError("server", 409, "has_file"));
    const wrapper = await open(WITHOUT(), WITH_FILE(), WITHOUT());
    await wrapper.get("[data-test=fetch-start]").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-test=fetch-status]").text()).toBe(t("entryPage.fetch.done"));

    await ask(wrapper);
    await confirm(wrapper);

    expect(wrapper.get("[data-test=fetch-status]").text()).toBe("");
    expect(wrapper.find("[data-test=fetch-start]").exists()).toBe(true);
  });

  it("is offered to nobody the server does not offer it to", async () => {
    const wrapper = await open(detail({ file: FILE }));

    expect(wrapper.find("[data-test=file-remove]").exists()).toBe(false);
  });
});
