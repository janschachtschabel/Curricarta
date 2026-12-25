import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type SourceDetail } from "@/api";
import SourceRights from "@/components/SourceRights.vue";
import { t } from "@/i18n/de";
import { seenBy } from "@/publicationWords";

import { violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { deferred, detail } from "./registerEntries";

let shown: VueWrapper | null = null;
const PUBLISHED = documentOf({ id: "d2", published_at: "2026-11-04T10:00:00Z" });

async function form(changes: Partial<SourceDetail> = {}): Promise<VueWrapper> {
  shown = mount(SourceRights, { props: { source: detail(changes) }, attachTo: document.body });
  await flushPromises();
  return shown;
}

const field = (wrapper: VueWrapper, name: string) => wrapper.get<HTMLInputElement>(`[data-test=rights-${name}]`);
const seen = (wrapper: VueWrapper) => wrapper.findAll("[data-test=seen] li").map((one) => one.text());
const dialog = () => document.querySelector<HTMLElement>("[role=dialog]");
async function save(wrapper: VueWrapper): Promise<void> {
  await wrapper.get("form").trigger("submit");
  await flushPromises();
}
async function answer(which: "confirm" | "cancel"): Promise<void> {
  dialog()?.querySelector<HTMLElement>(`[data-test=${which}]`)?.click();
  await flushPromises();
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "listDocuments").mockResolvedValue([documentOf({ id: "d1" }), PUBLISHED]);
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  document.body.innerHTML = "";
});

describe("the rights status of an entry", () => {
  it("shows the status as it is, what others see by it, and how many curricula it holds for", async () => {
    const wrapper = await form({ rights_status: "unklar" });

    expect(field(wrapper, "status").element.value).toBe("unklar");
    expect(field(wrapper, "evidence").element.value).toBe("");
    expect(seen(wrapper)).toEqual(seenBy(detail(), "unklar"));
    expect(wrapper.text()).toContain("Aus dieser Quelle ist 1 Lehrplan freigegeben. Für ihn gilt ein neuer Status, sobald du ihn speicherst.");
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("says by the status chosen what others would see, before it is saved", async () => {
    const wrapper = await form({ rights_status: "unklar" });

    await field(wrapper, "status").setValue("amtlich");

    expect(seen(wrapper)).toEqual(seenBy(detail(), "amtlich"));
    expect(seen(wrapper)[0]).toContain("und Wortlaut");
  });

  it("says that none is published yet, and that it does not know where that was not read", async () => {
    vi.spyOn(api, "listDocuments").mockResolvedValue([documentOf({ id: "d1" })]);
    expect((await form()).text()).toContain("Aus dieser Quelle ist noch kein Lehrplan freigegeben.");
    shown?.unmount();

    vi.spyOn(api, "listDocuments").mockRejectedValue(new ApiError("network", 0));
    expect((await form()).text()).toContain("Ob aus dieser Quelle schon Lehrpläne freigegeben sind, wurde nicht geladen.");
  });

  it("asks once more before a status opens the wording, and says so; no is no", async () => {
    const sent = vi.spyOn(api, "updateSource").mockResolvedValue(detail({ rights_status: "amtlich", rights_evidence: "§ 5" }));
    const wrapper = await form({ rights_status: "unklar" });
    await field(wrapper, "status").setValue("amtlich");
    await field(wrapper, "evidence").setValue(" § 5 ");

    await save(wrapper);
    expect(sent).not.toHaveBeenCalled();
    expect(dialog()?.textContent).toContain("Andere können dann den Wortlaut lesen");
    expect(dialog()?.textContent).toContain("ist 1 Lehrplan freigegeben");
    expect(await violations(document.body.innerHTML)).toEqual([]);
    await answer("cancel");
    expect(dialog()).toBeNull();
    expect(sent).not.toHaveBeenCalled();
    expect(field(wrapper, "status").element.value).toBe("amtlich"); // the draft stays

    await save(wrapper);
    await answer("confirm");
    expect(sent).toHaveBeenCalledExactlyOnceWith("s1", { rights_status: "amtlich", rights_evidence: "§ 5" });
    expect(wrapper.emitted("changed")).toEqual([[expect.objectContaining({ rights_status: "amtlich" })]]);
    expect(wrapper.get("[role=status]").text()).toBe(t("entryPage.rights.saved"));
  });

  it.each([
    ["one that closes it", { rights_status: "amtlich", rights_evidence: "§ 5" }, "unklar", { rights_status: "unklar" }],
    ["one as open", { rights_status: "offen_lizenziert", rights_evidence: "S. 2", license: "CC0" }, "amtlich", { rights_status: "amtlich", rights_evidence: "neu" }],
    ["one as closed", { rights_status: "unklar" }, "geschuetzt", { rights_status: "geschuetzt", rights_evidence: "neu" }],
  ] as const)("saves without asking %s", async (_what, before, status, sentence) => {
    const sent = vi.spyOn(api, "updateSource").mockResolvedValue(detail({ rights_status: status }));
    const wrapper = await form(before);
    await field(wrapper, "status").setValue(status);
    if (status !== "unklar") await field(wrapper, "evidence").setValue("neu");

    await save(wrapper);

    expect(dialog()).toBeNull();
    expect(sent).toHaveBeenCalledExactlyOnceWith("s1", sentence);
  });

  // backend app/api/source_register.py, _check_terms: a new status stands on evidence of its own
  it("asks evidence of its own for a new status, and gives the old back with the old status", async () => {
    const sent = vi.spyOn(api, "updateSource");
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "Impressum" });
    expect(field(wrapper, "evidence").element.value).toBe("Impressum");

    await field(wrapper, "status").setValue("offen_lizenziert");
    expect(field(wrapper, "evidence").element.value).toBe("");
    wrapper.get<HTMLElement>("button[type=submit]").element.focus();
    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(dialog()).toBeNull();
    expect(wrapper.text()).toContain(t("entryPage.rights.evidenceMissing"));
    expect(wrapper.text()).toContain(t("entryPage.rights.licenseMissing"));
    expect(document.activeElement).toBe(field(wrapper, "evidence").element);
    expect(field(wrapper, "license").attributes("aria-invalid")).toBe("true");
    expect(await violations(wrapper.html())).toEqual([]);

    await field(wrapper, "status").setValue("geschuetzt");
    expect(field(wrapper, "evidence").element.value).toBe("Impressum");
  });

  it("keeps evidence typed as the status is chosen again", async () => {
    const wrapper = await form({ rights_status: "unklar" });
    await field(wrapper, "evidence").setValue("Impressum, S. 2");

    await field(wrapper, "status").setValue("geschuetzt");

    expect(field(wrapper, "evidence").element.value).toBe("Impressum, S. 2");
  });

  it("sends the licence alone where only that changed, an emptied one as none, and nothing where nothing did", async () => {
    const sent = vi.spyOn(api, "updateSource").mockResolvedValue(detail({ rights_status: "geschuetzt", rights_evidence: "x" }));
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x", license: "alt" });

    await save(wrapper);
    expect(sent).not.toHaveBeenCalled();
    expect(wrapper.get("[role=status]").text()).toBe(t("entryPage.rights.unchanged"));

    await field(wrapper, "license").setValue("");
    await save(wrapper);
    expect(sent).toHaveBeenCalledExactlyOnceWith("s1", { license: null });
  });

  it.each([
    ["evidence_missing", "evidence"],
    ["license_missing", "license"],
  ])("puts the server's own word at its field: %s", async (code, name) => {
    vi.spyOn(api, "updateSource").mockRejectedValue(new ApiError("server", 422, code));
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    await field(wrapper, "license").setValue("neu");

    await save(wrapper);

    expect(field(wrapper, name).attributes("aria-invalid")).toBe("true");
  });

  it("says a refusal, the draft kept", async () => {
    vi.spyOn(api, "updateSource").mockRejectedValue(new ApiError("server", 403));
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    await field(wrapper, "license").setValue("neu");

    await save(wrapper);

    expect(wrapper.get("[role=alert]").text()).toContain(t("entryPage.rights.saveFailed"));
    expect(field(wrapper, "license").element.value).toBe("neu");
  });

  it("reads the entry again where the answer was lost, and says how it stands", async () => {
    vi.spyOn(api, "updateSource").mockRejectedValue(new ApiError("network", 0));
    const now = detail({ rights_status: "unklar" });
    vi.spyOn(api, "getSource").mockResolvedValue(now);
    const wrapper = await form({ rights_status: "amtlich", rights_evidence: "§ 5" });
    await field(wrapper, "status").setValue("unklar");

    await save(wrapper);

    expect(wrapper.emitted("changed")).toEqual([[now]]);
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(wrapper.get("[role=status]").text()).toBe(t("entryPage.rights.saved"));
  });

  it("says that it was not saved where the entry read again stands as before, and that it is not known where it cannot be read", async () => {
    const before = { rights_status: "amtlich", rights_evidence: "§ 5" } as const;
    vi.spyOn(api, "updateSource").mockRejectedValue(new ApiError("network", 0));
    const read = vi.spyOn(api, "getSource").mockResolvedValue(detail(before));
    const wrapper = await form(before);
    await field(wrapper, "status").setValue("unklar");
    await save(wrapper);
    expect(wrapper.get("[role=alert]").text()).toContain(t("entryPage.rights.saveFailed"));

    read.mockRejectedValue(new ApiError("network", 0));
    await save(wrapper);
    expect(wrapper.get("[role=alert]").text()).toContain(t("entryPage.rights.saveUnknown"));
  });

  it("sends once however often it is pressed", async () => {
    const answered = deferred<SourceDetail>();
    const sent = vi.spyOn(api, "updateSource").mockReturnValue(answered.promise);
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    await field(wrapper, "license").setValue("neu");
    await save(wrapper);
    await save(wrapper);

    expect(sent).toHaveBeenCalledTimes(1);
    expect(wrapper.get("button[type=submit]").attributes("aria-disabled")).toBe("true");
  });
});
