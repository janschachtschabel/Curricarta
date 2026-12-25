import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type SourceDetail } from "@/api";
import SourceRights from "@/components/SourceRights.vue";
import { t } from "@/i18n/de";
import { seenBy } from "@/publicationWords";
import { router } from "@/router";

import { violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { deferred, detail } from "./registerEntries";

let shown: VueWrapper | null = null;
/** The entry as the server holds it: what is read again before anything is sent. */
let held: SourceDetail;
let clock = 0;
const PUBLISHED = documentOf({ id: "d2", published_at: "2026-11-04T10:00:00Z" });

async function form(changes: Partial<SourceDetail> = {}): Promise<VueWrapper> {
  held = detail(changes);
  shown = mount(SourceRights, {
    props: { source: held, onChanged: (now: SourceDetail) => void shown?.setProps({ source: now }) },
    attachTo: document.body,
    global: { plugins: [router] },
  });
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
  clock += 1000; // read first: a press at once is one of a double click
  dialog()?.querySelector<HTMLElement>(`[data-test=${which}]`)?.click();
  await flushPromises();
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "listDocuments").mockResolvedValue([documentOf({ id: "d1" }), PUBLISHED]);
  vi.spyOn(api, "getSource").mockImplementation(() => Promise.resolve(held));
  vi.spyOn(performance, "now").mockImplementation(() => clock);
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
    expect(sent).toHaveBeenCalledExactlyOnceWith("s1", { rights_status: "amtlich", rights_evidence: "§ 5", rights_status_seen: "unklar" });
    expect(wrapper.emitted("changed")).toEqual([[expect.objectContaining({ rights_status: "amtlich" })]]);
    expect(wrapper.get("[data-test=rights-said]").text()).toBe(t("entryPage.rights.saved"));
  });

  it.each([
    ["one that closes it", { rights_status: "amtlich", rights_evidence: "§ 5" }, "unklar", { rights_status: "unklar" }],
    ["one as open", { rights_status: "offen_lizenziert", rights_evidence: "S. 2", license: "CC0" }, "amtlich", { rights_status: "amtlich", rights_evidence: "neu", license: null }],
    ["one as closed", { rights_status: "unklar" }, "geschuetzt", { rights_status: "geschuetzt", rights_evidence: "neu" }],
  ] as const)("saves without asking %s", async (_what, before, status, sentence) => {
    const sent = vi.spyOn(api, "updateSource").mockResolvedValue(detail({ rights_status: status }));
    const wrapper = await form(before);
    await field(wrapper, "status").setValue(status);
    if (status !== "unklar") await field(wrapper, "evidence").setValue("neu");

    await save(wrapper);

    expect(dialog()).toBeNull();
    expect(sent).toHaveBeenCalledExactlyOnceWith("s1", { ...sentence, rights_status_seen: before.rights_status });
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
    expect(wrapper.get("[data-test=rights-said]").text()).toBe("Nichts geändert: Es gilt weiter „geschützt“.");

    await field(wrapper, "license").setValue("");
    await save(wrapper);
    expect(sent).toHaveBeenCalledExactlyOnceWith("s1", { license: null, rights_status_seen: "geschuetzt" });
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
    const wrapper = await form({ rights_status: "amtlich", rights_evidence: "§ 5" });
    vi.spyOn(api, "getSource").mockResolvedValueOnce(held).mockResolvedValue(now);
    await field(wrapper, "status").setValue("unklar");

    await save(wrapper);

    expect(wrapper.emitted("changed")).toEqual([[now]]);
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(wrapper.get("[data-test=rights-said]").text()).toBe(t("entryPage.rights.saved"));
  });

  it("says that it was not saved where the entry read again stands as before, and that it is not known where it cannot be read", async () => {
    const before = { rights_status: "amtlich", rights_evidence: "§ 5" } as const;
    vi.spyOn(api, "updateSource").mockRejectedValue(new ApiError("network", 0));
    const wrapper = await form(before);
    await field(wrapper, "status").setValue("unklar");
    await save(wrapper);
    expect(wrapper.get("[role=alert]").text()).toContain(t("entryPage.rights.saveFailed"));

    vi.spyOn(api, "getSource").mockResolvedValueOnce(held).mockRejectedValue(new ApiError("network", 0));
    await save(wrapper);
    expect(wrapper.get("[role=alert]").text()).toBe(t("entryPage.rights.saveUnknown")); // and no second piece of advice
  });

  // backend app/core/auth.py, shows_whole: nothing that shows nothing, one spelling (review A7, I-1)
  it("sends what was typed or pasted as the server takes it: plain spaces, no hidden signs, one spelling", async () => {
    const sent = vi.spyOn(api, "updateSource").mockResolvedValue(detail());
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    await field(wrapper, "evidence").setValue(" §\u00a05 Abs.\n  1,\tBe\u00adhörde\u200b, a\u0308mtlich\ufeff ");
    await field(wrapper, "license").setValue("CC\u202fBY");

    await save(wrapper);

    expect(sent).toHaveBeenCalledExactlyOnceWith("s1", {
      rights_evidence: "§ 5 Abs. 1, Behörde, ämtlich",
      license: "CC BY",
      rights_status_seen: "geschuetzt",
    });
  });

  it("takes what shows nothing for missing, and what is too long once cleaned is said at its field", async () => {
    const sent = vi.spyOn(api, "updateSource");
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    await field(wrapper, "evidence").setValue("\u200b\u00a0");
    await field(wrapper, "license").setValue("\ufb2c".repeat(100)); // three signs each in the one spelling

    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain(t("entryPage.rights.evidenceMissing"));
    expect(wrapper.text()).toContain("Kürze den Text auf höchstens 200 Zeichen.");
  });

  it("names the field whose text the server does not take all the same", async () => {
    vi.spyOn(api, "updateSource").mockRejectedValue(
      new ApiError("server", 422, "validation_failed", "", { errors: [{ loc: ["body", "license"], type: "value_error" }] }),
    );
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    await field(wrapper, "license").setValue("neu");

    await save(wrapper);

    expect(field(wrapper, "license").attributes("aria-invalid")).toBe("true");
    expect(wrapper.text()).toContain("Der Server nimmt diesen Text nicht an. Tippe ihn von Hand, statt ihn einzufügen.");
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
  });

  // review A7, I-2: the page may be old by the time it is sent
  it("sends nothing where the entry was changed meanwhile, shows how it stands, and keeps what was typed", async () => {
    const sent = vi.spyOn(api, "updateSource");
    const wrapper = await form({ rights_status: "amtlich", rights_evidence: "§ 5" });
    await field(wrapper, "status").setValue("offen_lizenziert");
    await field(wrapper, "evidence").setValue("Impressum");
    await field(wrapper, "license").setValue("CC0");
    held = detail({ rights_status: "geschuetzt", rights_evidence: "Vertrag" });

    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(dialog()).toBeNull();
    expect(wrapper.emitted("changed")).toEqual([[held]]);
    expect(wrapper.get("[role=alert]").text()).toContain("Es wurde nichts gespeichert, denn die Quelle oder ihre Freigaben haben sich inzwischen geändert.");
    expect(wrapper.get("[role=alert]").text()).toContain("Der Rechtestatus ist jetzt „geschützt“.");
    expect(["status", "evidence", "license"].map((name) => field(wrapper, name).element.value)).toEqual(["offen_lizenziert", "Impressum", "CC0"]);

    await save(wrapper); // pressed anew it opens the wording, and asks
    expect(dialog()).not.toBeNull();
  });

  it("does not send a status that nobody chose: what was not touched follows the entry", async () => {
    const sent = vi.spyOn(api, "updateSource").mockResolvedValue(detail());
    const wrapper = await form({ rights_status: "amtlich", rights_evidence: "§ 5" });
    await field(wrapper, "license").setValue("neu");
    held = detail({ rights_status: "geschuetzt", rights_evidence: "Vertrag" });
    await save(wrapper);

    expect(["status", "evidence", "license"].map((name) => field(wrapper, name).element.value)).toEqual(["geschuetzt", "Vertrag", "neu"]);
    await save(wrapper);
    expect(sent).toHaveBeenCalledExactlyOnceWith("s1", { license: "neu", rights_status_seen: "geschuetzt" });
  });

  it("stops where only the evidence was changed meanwhile: it would be overwritten unseen", async () => {
    const sent = vi.spyOn(api, "updateSource");
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    await field(wrapper, "license").setValue("neu");
    held = detail({ rights_status: "geschuetzt", rights_evidence: "Vertrag" });

    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(field(wrapper, "evidence").element.value).toBe("Vertrag");
  });

  it("knows its own evidence again after a lost answer, however it was spelt", async () => {
    vi.spyOn(api, "updateSource").mockImplementation(() => {
      held = detail({ rights_status: "geschuetzt", rights_evidence: "\u00e4mtlich" });
      return Promise.reject(new ApiError("network", 0));
    });
    const wrapper = await form({ rights_status: "unklar" });
    await field(wrapper, "status").setValue("geschuetzt");
    await field(wrapper, "evidence").setValue("a\u0308mtlich");

    await save(wrapper);

    expect(wrapper.get("[data-test=rights-said]").text()).toBe(t("entryPage.rights.saved"));
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
  });

  it("stops where another number of curricula is published than was said, and asks by the new one", async () => {
    vi.spyOn(api, "listDocuments").mockResolvedValue([documentOf({ id: "d1" })]);
    const wrapper = await form({ rights_status: "unklar" });
    await field(wrapper, "status").setValue("amtlich");
    await field(wrapper, "evidence").setValue("§ 5");
    vi.spyOn(api, "listDocuments").mockResolvedValue([PUBLISHED]);

    await save(wrapper);
    expect(dialog()).toBeNull();
    expect(wrapper.get("[role=alert]").text()).toContain("Aus dieser Quelle ist 1 Lehrplan freigegeben.");

    await save(wrapper);
    expect(dialog()?.textContent).toContain("ist 1 Lehrplan freigegeben");
  });

  it("reads again where the server finds the status changed between the reading and the sending", async () => {
    vi.spyOn(api, "updateSource").mockImplementation(() => {
      held = detail({ rights_status: "geschuetzt", rights_evidence: "Vertrag" });
      return Promise.reject(new ApiError("server", 409, "rights_changed"));
    });
    const wrapper = await form({ rights_status: "amtlich", rights_evidence: "§ 5" });
    await field(wrapper, "license").setValue("neu");

    await save(wrapper);

    expect(wrapper.get("[role=alert]").text()).toContain("Der Rechtestatus ist jetzt „geschützt“.");
    expect(wrapper.emitted("changed")).toEqual([[held]]);
    expect(field(wrapper, "license").element.value).toBe("neu");
  });

  // a browser repeats a request whose answer was lost: the repeat meets what the first one saved
  it("says saved where the refusal is of its own saving, sent twice", async () => {
    vi.spyOn(api, "updateSource").mockImplementation(() => {
      held = detail({ rights_status: "offen_lizenziert", rights_evidence: "Impressum", license: "CC0" });
      return Promise.reject(new ApiError("server", 409, "rights_changed"));
    });
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    await field(wrapper, "status").setValue("offen_lizenziert");
    await field(wrapper, "evidence").setValue("Impressum");
    await field(wrapper, "license").setValue("CC0");

    await save(wrapper);
    await answer("confirm");

    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(wrapper.get("[data-test=rights-said]").text()).toBe(t("entryPage.rights.saved"));
    expect(wrapper.emitted("changed")).toEqual([[held]]);
  });

  it.each([
    ["the evidence was changed", () => void (held = detail({ rights_status: "unklar", rights_evidence: "Vertrag" }))],
    ["a curriculum was published", () => void vi.spyOn(api, "listDocuments").mockResolvedValue([PUBLISHED, { ...PUBLISHED, id: "d3" }])],
  ])("sends nothing on yes where %s while the question stood", async (_what, meanwhile) => {
    const sent = vi.spyOn(api, "updateSource").mockResolvedValue(detail());
    const wrapper = await form({ rights_status: "unklar" });
    await field(wrapper, "status").setValue("amtlich");
    await field(wrapper, "evidence").setValue("§ 5");
    await save(wrapper);
    meanwhile();

    await answer("confirm");

    expect(sent).not.toHaveBeenCalled();
    expect(wrapper.get("[role=alert]").text()).toContain("Es wurde nichts gespeichert");
    expect(field(wrapper, "evidence").element.value).toBe("§ 5");
    await save(wrapper);
    await answer("confirm");
    expect(sent).toHaveBeenCalledTimes(1);
  });

  it("sends nothing where the entry cannot be read before", async () => {
    const sent = vi.spyOn(api, "updateSource");
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    await field(wrapper, "license").setValue("neu");
    vi.spyOn(api, "getSource").mockRejectedValue(new ApiError("network", 0));

    await save(wrapper);

    expect(sent).not.toHaveBeenCalled();
    expect(wrapper.get("[role=alert]").text()).toContain(t("entryPage.rights.saveFailed"));
  });

  it("does not say it was not saved where the answer was lost and another changed the entry after", async () => {
    const wrapper = await form({ rights_status: "unklar" });
    vi.spyOn(api, "updateSource").mockImplementation(() => {
      held = detail({ rights_status: "geschuetzt", rights_evidence: "anders" });
      return Promise.reject(new ApiError("network", 0));
    });
    await field(wrapper, "status").setValue("geschuetzt");
    await field(wrapper, "evidence").setValue("Vertrag");

    await save(wrapper);

    const alert = wrapper.get("[role=alert]").text();
    expect(alert).not.toContain("nicht gespeichert");
    expect(alert).toContain("Ob deine Eingaben gespeichert wurden, ist nicht bekannt.");
    expect(alert).toContain("Der Rechtestatus ist jetzt „geschützt“.");
  });

  it("takes no second click of a double click for an answer to the question", async () => {
    const sent = vi.spyOn(api, "updateSource").mockResolvedValue(detail());
    const wrapper = await form({ rights_status: "unklar" });
    await field(wrapper, "status").setValue("amtlich");
    await field(wrapper, "evidence").setValue("§ 5");
    await save(wrapper);

    for (const which of ["confirm", "cancel"]) dialog()?.querySelector<HTMLElement>(`[data-test=${which}]`)?.click();
    await flushPromises();

    expect(sent).not.toHaveBeenCalled();
    expect(dialog()).not.toBeNull();
  });

  it("says of an account's own file that it opens with a published curriculum, not before", async () => {
    vi.spyOn(api, "listDocuments").mockResolvedValue([]);
    const wrapper = await form({ rights_status: "unklar", provenance: "upload", mine: true });
    await field(wrapper, "status").setValue("amtlich");
    await field(wrapper, "evidence").setValue("§ 5");
    await save(wrapper);

    expect(dialog()?.textContent).toContain("Sobald ein Lehrplan daraus freigegeben ist, können andere seinen Wortlaut lesen");
    expect(dialog()?.textContent).not.toContain("Andere können dann");
  });

  it("says aloud what others would see as another status is chosen, the field described by that sentence alone", async () => {
    const wrapper = await form({ rights_status: "amtlich", rights_evidence: "§ 5" });
    const described = document.getElementById(field(wrapper, "status").attributes("aria-describedby")?.split(" ")[0] ?? "");
    expect(described?.textContent).toBe(seenBy(held, "amtlich")[0]);
    expect(wrapper.get("[data-test=rights-effect]").text()).toBe("");

    await field(wrapper, "status").setValue("geschuetzt");

    expect(wrapper.get("[data-test=rights-effect]").attributes("role")).toBe("status");
    expect(wrapper.get("[data-test=rights-effect]").text()).toBe(seenBy(held, "geschuetzt")[0]);
  });

  it("keeps what is typed while the answer is awaited", async () => {
    const answered = deferred<SourceDetail>();
    vi.spyOn(api, "updateSource").mockReturnValue(answered.promise);
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    await field(wrapper, "license").setValue("neu ");
    await save(wrapper);
    await field(wrapper, "evidence").setValue("x, S. 2");
    answered.resolve(detail({ rights_status: "geschuetzt", rights_evidence: "x", license: "neu" }));
    await flushPromises();

    expect(field(wrapper, "license").element.value).toBe("neu");
    expect(field(wrapper, "evidence").element.value).toBe("x, S. 2");
  });

  // second look, N1: "saved" stood below another status, chosen and not saved
  it("says no more that it is saved once something is changed again", async () => {
    vi.spyOn(api, "updateSource").mockImplementation(() => Promise.resolve((held = detail({ rights_status: "unklar" }))));
    const wrapper = await form({ rights_status: "amtlich", rights_evidence: "§ 5" });
    await field(wrapper, "status").setValue("unklar");
    await save(wrapper);
    expect(wrapper.get("[data-test=rights-said]").text()).toBe(t("entryPage.rights.saved"));

    await field(wrapper, "status").setValue("geschuetzt");
    expect(wrapper.get("[data-test=rights-said]").text()).toBe("");
  });

  // second look, N2: "Nichts geändert." while others read the wording
  it("says what holds now where nothing was changed here, but elsewhere", async () => {
    const wrapper = await form({ rights_status: "geschuetzt", rights_evidence: "x" });
    held = detail({ rights_status: "amtlich", rights_evidence: "§ 5" });

    await save(wrapper);

    expect(wrapper.get("[data-test=rights-said]").text()).toBe("");
    expect(wrapper.get("[role=alert]").text()).toContain("Der Rechtestatus ist jetzt „amtliches Werk“.");
    expect(field(wrapper, "status").element.value).toBe("amtlich");
  });

  // second look, N6; backend app/db/access.py, content_open
  it("says ahead of saving that an open status opens the register's own file with nothing published, too", async () => {
    vi.spyOn(api, "listDocuments").mockResolvedValue([]);
    const file = { name: "plan.pdf" } as SourceDetail["file"];
    const words = "Auch ohne freigegebenen Lehrplan kann dann jedes Konto den vollständigen Text der Quelldatei lesen, falls die Administration ihn nicht sperrt.";
    const wrapper = await form({ rights_status: "unklar", file });
    expect(wrapper.text()).not.toContain(words);

    await field(wrapper, "status").setValue("amtlich");
    expect(wrapper.get("[data-test=file-open]").text()).toBe(words);
    expect(wrapper.get("[data-test=rights-effect]").text()).toContain(words);
    expect(await violations(wrapper.html())).toEqual([]);
    shown?.unmount();

    // an account's own opens by a published curriculum alone
    const own = await form({ rights_status: "amtlich", rights_evidence: "§ 5", file, provenance: "upload" });
    expect(own.text()).not.toContain(words);
  });

  // second look, N7
  it("takes an open licence out of the field with its status, and gives it back with it", async () => {
    const wrapper = await form({ rights_status: "offen_lizenziert", rights_evidence: "S. 2", license: "CC0" });

    await field(wrapper, "status").setValue("geschuetzt");
    expect(field(wrapper, "license").element.value).toBe("");
    await field(wrapper, "status").setValue("offen_lizenziert");
    expect(field(wrapper, "license").element.value).toBe("CC0");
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
