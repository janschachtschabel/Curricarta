import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type CurriculumDocument, type Me } from "@/api";
import { isolate } from "@/bidi";
import DocumentFreeze from "@/components/DocumentFreeze.vue";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";

import { violations } from "./axe";
import { documentOf } from "./documentFixtures";

let shown: VueWrapper | null = null;

const EDITOR: Me = { id: "a2", name: "Redakteurin", roles: ["redaktion"] };
// what its IRI is made of all set, as the page can tell: the rest is the server's to say
const WORK = { id: "w1", title: "Kernlehrplan Physik", region: "DE-NW", short_title: "klp-physik", iri: null };
const DOCUMENT = documentOf({ title: "Kernlehrplan Physik", revision: 2, work: WORK, issuer: "MSB NRW", edition: "2019" });
const BARE = documentOf({ title: "Kernlehrplan Physik" });
const FROZEN = { ...DOCUMENT, iri: "https://example.org/kk/doc/x", frozen_at: "2026-10-31T10:00:00Z" };

function section(document: CurriculumDocument = DOCUMENT, me: Me = EDITOR): VueWrapper {
  setSession(me);
  shown = mount(DocumentFreeze, { props: { document }, global: { plugins: [router] }, attachTo: globalThis.document.body });
  return shown;
}

const freezeButton = (wrapper: VueWrapper) => wrapper.get("[data-test=freeze]");
const dialog = (wrapper: VueWrapper) => wrapper.get("[role=dialog]");

async function confirmFreeze(wrapper: VueWrapper): Promise<void> {
  await freezeButton(wrapper).trigger("click");
  await flushPromises();
  await wrapper.get("[data-test=confirm]").trigger("click");
  await flushPromises();
}

beforeEach(() => {
  vi.restoreAllMocks();
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  globalThis.document.body.innerHTML = "";
  clearSession();
});

describe("freezing a document", () => {
  it("is offered to an editor while the document is open, with what it does", async () => {
    const wrapper = section();

    expect(wrapper.get("h2").text()).toBe(t("documents.page.freeze.heading"));
    expect(wrapper.text()).toContain(t("documents.page.freeze.intro"));
    expect(freezeButton(wrapper).text()).toBe(t("documents.page.freeze.button"));
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("is offered to no one else, and not once frozen", () => {
    expect(section(DOCUMENT, { ...EDITOR, roles: ["nutzer"] }).html()).toBe("<!--v-if-->");
    shown?.unmount();
    expect(section(FROZEN).html()).toBe("<!--v-if-->");
  });

  it("asks first, naming the document and what follows, the keyboard on Cancel", async () => {
    const sent = vi.spyOn(api, "freezeDocument");
    const wrapper = section();

    await freezeButton(wrapper).trigger("click");
    await flushPromises();

    expect(dialog(wrapper).text()).toContain(t("documents.page.freeze.title"));
    expect(dialog(wrapper).text()).toContain(t("documents.page.freeze.message", { title: isolate("Kernlehrplan Physik"), revision: 2 }));
    const list = dialog(wrapper).get("ul");
    expect(list.findAll("li")).toHaveLength(4);
    expect(dialog(wrapper).attributes("aria-describedby")).toContain(list.attributes("id"));
    expect(globalThis.document.activeElement).toBe(wrapper.get("[data-test=cancel]").element);
    expect(await violations(wrapper.html())).toEqual([]);

    await wrapper.get("[data-test=cancel]").trigger("click");
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(sent).not.toHaveBeenCalled();
  });

  it("says before the question is answered that its work is of another country", async () => {
    const words = "Der Lehrplan nennt Bayern, sein Werk Nordrhein-Westfalen.";
    const wrapper = section({ ...DOCUMENT, regions: ["DE-BY"] });
    await freezeButton(wrapper).trigger("click");
    const described = dialog(wrapper).attributes("aria-describedby")!.split(" ").map((id) => globalThis.document.getElementById(id)?.textContent);
    expect(described.join(" ")).toContain(words);
    expect(described.join(" ")).toContain("ändere vorher unter „Werk und Ausgabe“ das Werk oder die Länder.");
    expect(await violations(wrapper.html())).toEqual([]);
    shown?.unmount();

    // named by an IRI, of its work's country among others, or of none of its own: nothing to say
    for (const changes of [{ regions: ["DE-BY"], iri: "https://example.org/doc/a" }, { regions: ["DE-BY", "DE-NW"] }, { regions: [] }]) {
      const quiet = section({ ...DOCUMENT, ...changes });
      await freezeButton(quiet).trigger("click");
      expect(dialog(quiet).text()).not.toContain("Das Land passt nicht zum Werk");
      shown?.unmount();
    }
  });

  it("freezes on yes and hands the frozen document to the page", async () => {
    const sent = vi.spyOn(api, "freezeDocument").mockResolvedValue(FROZEN);
    const wrapper = section();

    await confirmFreeze(wrapper);

    expect(sent).toHaveBeenCalledWith("d1", false, "x5-1");
    expect(wrapper.emitted("frozen")).toEqual([[FROZEN]]);
  });

  it("asks again where the findings name violations, by their count, and takes them on yes", async () => {
    const sent = vi
      .spyOn(api, "freezeDocument")
      .mockRejectedValueOnce(new ApiError("server", 409, "has_violations", "Violations.", { violations: 3 }))
      .mockResolvedValue(FROZEN);
    const wrapper = section();

    await confirmFreeze(wrapper);
    expect(dialog(wrapper).text()).toContain(t("documents.page.freeze.violationsTitle"));
    expect(dialog(wrapper).text()).toContain(t("documents.page.freeze.violationsMessage", { count: 3 }));
    await wrapper.get("[data-test=confirm]").trigger("click");
    await flushPromises();

    expect(sent).toHaveBeenLastCalledWith("d1", true, "x5-1");
    expect(wrapper.emitted("frozen")).toEqual([[FROZEN]]);
  });

  it("takes no violations where the second question is answered no", async () => {
    const sent = vi
      .spyOn(api, "freezeDocument")
      .mockRejectedValue(new ApiError("server", 409, "has_violations", "Violations.", { violations: 1 }));
    const wrapper = section();

    await confirmFreeze(wrapper);
    await wrapper.get("[data-test=cancel]").trigger("click");
    await flushPromises();

    expect(sent).toHaveBeenCalledTimes(1);
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
  });

  // the irreversible dialog opened with work, issuer and edition unset (UI review m5)
  it("lists what its IRI is made of, each with whether it is set", () => {
    const wrapper = section({ ...DOCUMENT, issuer: "  ", edition: null });

    const items = wrapper.findAll("[data-test=freeze-check]").map((item) => item.text());
    expect(items).toEqual([
      t("documents.page.freeze.check.set", { what: t("documents.page.freeze.part.work") }),
      t("documents.page.freeze.check.set", { what: t("documents.page.freeze.part.region") }),
      t("documents.page.freeze.check.set", { what: t("documents.page.freeze.part.short_title") }),
      t("documents.page.freeze.check.missing", { what: t("documents.page.freeze.part.issuer") }),
      t("documents.page.freeze.check.missing", { what: t("documents.page.freeze.part.edition") }),
    ]);
  });

  it("lists the work's land and short title only once there is a work, as the server asks for them", () => {
    const wrapper = section(BARE);

    expect(wrapper.findAll("[data-test=freeze-check]")).toHaveLength(3);
  });

  it("says what is missing when pressed, without asking the irreversible question", async () => {
    const sent = vi.spyOn(api, "freezeDocument");
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve({ ...BARE }));
    const wrapper = section(BARE);

    await freezeButton(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(sent).not.toHaveBeenCalled();
    const missing = new Intl.ListFormat("de-DE").format([
      t("documents.page.freeze.missing.work"),
      t("documents.page.freeze.missing.issuer"),
      t("documents.page.freeze.missing.edition"),
    ]);
    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.freeze.incomplete", { missing }));
    expect(await violations(wrapper.html())).toEqual([]);
  });

  // "Herausgeber: gesetzt" stood beside "fehlt noch: der Herausgeber" (UI review 1, findings 6 and 9)
  it("takes an issuer or edition of no ASCII letter or digit for missing, as the server's slug does", async () => {
    const sent = vi.spyOn(api, "freezeDocument");
    const odd = { ...DOCUMENT, issuer: "–", edition: "α" };
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve({ ...odd }));
    const wrapper = section(odd);

    const items = wrapper.findAll("[data-test=freeze-check]").map((item) => item.text());
    expect(items.slice(3)).toEqual([
      t("documents.page.freeze.check.missing", { what: t("documents.page.freeze.part.issuer") }),
      t("documents.page.freeze.check.missing", { what: t("documents.page.freeze.part.edition") }),
    ]);
    await freezeButton(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(sent).not.toHaveBeenCalled();
    const missing = new Intl.ListFormat("de-DE").format([
      t("documents.page.freeze.missing.issuer"),
      t("documents.page.freeze.missing.edition"),
    ]);
    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.freeze.incomplete", { missing }));
  });

  it("reads the document again before it says a part is missing: set meanwhile, it asks", async () => {
    const read = vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve({ ...DOCUMENT }));
    const wrapper = section({ ...DOCUMENT, edition: null });

    await freezeButton(wrapper).trigger("click");
    await flushPromises();

    expect(read).toHaveBeenCalledWith("d1");
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(dialog(wrapper).text()).toContain(t("documents.page.freeze.title"));
    // the page reads it, so the list says what the server holds
    expect(wrapper.emitted("changed")).toHaveLength(1);
  });

  // a second press set the same words, and a screen reader said nothing (UI review 1, finding 13)
  it("says what is missing anew at each press", async () => {
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve({ ...BARE }));
    const wrapper = section(BARE);
    await freezeButton(wrapper).trigger("click");
    await flushPromises();
    const first = wrapper.get("[role=alert]").element.textContent;

    await freezeButton(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.get("[role=alert]").element.textContent).not.toBe(first);
  });

  it("takes its words back once the parts change", async () => {
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve({ ...BARE }));
    const wrapper = section(BARE);
    await freezeButton(wrapper).trigger("click");
    await flushPromises();
    expect(wrapper.find("[role=alert]").exists()).toBe(true);

    await wrapper.setProps({ document: DOCUMENT });
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
  });

  it("has the document read again where the server finds a part missing the page holds as set", async () => {
    vi.spyOn(api, "freezeDocument").mockRejectedValue(
      new ApiError("server", 409, "incomplete", "Incomplete.", { missing: ["issuer"] }),
    );
    const wrapper = section();

    await confirmFreeze(wrapper);

    expect(wrapper.emitted("changed")).toHaveLength(1);
    // read again as the server found it, the page keeps its words
    await wrapper.setProps({ document: { ...DOCUMENT, issuer: null } });
    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.freeze.missing.issuer"));
  });

  it("keeps its words where the page reads the document as it was read again for them", async () => {
    const fresh = { ...DOCUMENT, edition: null };
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve({ ...fresh }));
    const wrapper = section({ ...DOCUMENT, issuer: null, edition: null });

    await freezeButton(wrapper).trigger("click");
    await flushPromises();
    expect(wrapper.emitted("changed")).toHaveLength(1);
    await wrapper.setProps({ document: fresh });

    const missing = t("documents.page.freeze.incomplete", { missing: t("documents.page.freeze.missing.edition") });
    expect(wrapper.get("[role=alert]").text()).toContain(missing);
  });

  it("names what is missing for the IRI, item by item", async () => {
    vi.spyOn(api, "freezeDocument").mockRejectedValue(
      new ApiError("server", 409, "incomplete", "Incomplete.", { missing: ["work", "issuer"] }),
    );
    const wrapper = section();

    await confirmFreeze(wrapper);

    // a German list: "das Werk und der Herausgeber"
    const missing = new Intl.ListFormat("de-DE").format([
      t("documents.page.freeze.missing.work"),
      t("documents.page.freeze.missing.issuer"),
    ]);
    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.freeze.incomplete", { missing }));
  });

  it("says a check owed, with the way to the tree where it is checked", async () => {
    vi.spyOn(api, "freezeDocument").mockRejectedValue(new ApiError("server", 409, "check_owed", "Owed.", { unchecked: 0 }));
    const wrapper = section();

    await confirmFreeze(wrapper);

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("check_owed"));
    // a check owed without a change of the editors': the check was extended (a new graph version)
    expect(wrapper.get("[role=alert]").text()).toContain("seit die Prüfung erweitert wurde");
    expect(wrapper.get("[data-test=freeze-tree]").attributes("href")).toBe("/dokumente/d1/baum");
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("says a document closed meanwhile and has it read again; another refusal it only says", async () => {
    vi.spyOn(api, "freezeDocument")
      .mockRejectedValueOnce(new ApiError("server", 409, "job_open"))
      .mockRejectedValueOnce(new ApiError("server", 409, "no_iri_base"));
    const wrapper = section();

    await confirmFreeze(wrapper);
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("job_open"));
    expect(wrapper.emitted("changed")).toHaveLength(1);
    await confirmFreeze(wrapper);

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("no_iri_base"));
    expect(wrapper.emitted("changed")).toHaveLength(1);
  });

  // another editor changed it and had it checked, while this page stood open: what is frozen is what was shown
  it("says a document checked again since it was shown, has it read again and freezes nothing by itself", async () => {
    const sent = vi.spyOn(api, "freezeDocument").mockRejectedValue(new ApiError("server", 409, "changed_since", "Changed.", { checked_run: "x5-2" }));
    const wrapper = section();

    await confirmFreeze(wrapper);

    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("changed_since"));
    expect(wrapper.emitted("changed")).toHaveLength(1);
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(sent).toHaveBeenCalledTimes(1);
  });

  it("sends the check it was asked with, though the page reads another while the question stands", async () => {
    const sent = vi
      .spyOn(api, "freezeDocument")
      .mockRejectedValueOnce(new ApiError("server", 409, "has_violations", "Violations.", { violations: 3 }))
      .mockResolvedValue(FROZEN);
    const wrapper = section();
    await freezeButton(wrapper).trigger("click");
    await flushPromises();

    await wrapper.setProps({ document: { ...DOCUMENT, checked_run: "x5-2" } });
    await wrapper.get("[data-test=confirm]").trigger("click");
    await flushPromises();
    await wrapper.setProps({ document: { ...DOCUMENT, checked_run: "x5-3" } });
    await wrapper.get("[data-test=confirm]").trigger("click");
    await flushPromises();

    expect(sent.mock.calls).toEqual([["d1", false, "x5-1"], ["d1", true, "x5-1"]]);
  });

  // no check to send: the server would compare nothing, and take one made meanwhile
  it("asks nothing of a document the page knows no check of, and says the check owed", async () => {
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve({ ...DOCUMENT, checked_run: null }));
    const wrapper = section({ ...DOCUMENT, checked_run: null });

    await freezeButton(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("check_owed"));
    expect(wrapper.find("[data-test=freeze-tree]").exists()).toBe(true);
    expect(wrapper.emitted("changed")).toBeUndefined();
  });

  it("has the page read a document checked for the first time meanwhile, before it asks", async () => {
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve({ ...DOCUMENT }));
    const wrapper = section({ ...DOCUMENT, checked_run: null });

    await freezeButton(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(wrapper.get("[role=alert]").text()).toContain(refusalText("changed_since"));
    expect(wrapper.emitted("changed")).toHaveLength(1);
  });

  // an API of the image before does not name the check: undefined is no check to send
  it.each([
    ["the API names one by now", "x5-2", () => refusalText("changed_since")],
    ["there is none", null, () => refusalText("check_owed")],
    ["the API still names none", undefined, () => t("documents.page.freeze.checkUntold")],
  ])("reads a document again that names no check at all, and asks nothing: %s", async (_what, now, words) => {
    const told = (checked_run?: string | null) => ({ ...DOCUMENT, checked_run }) as CurriculumDocument;
    vi.spyOn(api, "getDocument").mockImplementation(() => Promise.resolve(told(now)));
    const wrapper = section(told());

    await freezeButton(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(wrapper.get("[role=alert]").text()).toContain(words());
    expect(wrapper.find("[data-test=freeze-tree]").exists()).toBe(now === null);
  });

  it("says another failure as one", async () => {
    vi.spyOn(api, "freezeDocument").mockRejectedValue(new ApiError("network", 0));
    const wrapper = section();

    await confirmFreeze(wrapper);

    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.freeze.failed"));
  });

  it("asks nothing more while it freezes", async () => {
    const sent = vi.spyOn(api, "freezeDocument").mockReturnValue(new Promise(() => {}));
    const wrapper = section();

    await confirmFreeze(wrapper);
    await freezeButton(wrapper).trigger("click");
    await flushPromises();

    expect(freezeButton(wrapper).attributes("aria-disabled")).toBe("true");
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(sent).toHaveBeenCalledTimes(1);
  });
});
