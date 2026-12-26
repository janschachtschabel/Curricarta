import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type CurriculumDocument, type SourceDetail } from "@/api";
import DocumentPublication from "@/components/DocumentPublication.vue";
import { t } from "@/i18n/de";
import { refusalText } from "@/refusals";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";

import { violations } from "./axe";
import { documentOf } from "./documentFixtures";
import { deferred, detail } from "./registerEntries";

const FROZEN = { frozen_at: "2026-11-03T10:00:00Z" };
const PUBLISHED = { ...FROZEN, published_at: "2026-11-04T10:00:00Z", may_withdraw: true };
let shown: VueWrapper | null = null;

function as(role: "nutzer" | "redaktion"): void {
  setSession({ id: "0190-a", name: "Konto", roles: [role] });
}

async function section(changes: Partial<CurriculumDocument> = FROZEN): Promise<VueWrapper> {
  shown = mount(DocumentPublication, {
    props: { document: documentOf(changes) },
    global: { plugins: [router] },
    attachTo: document.body,
  });
  await flushPromises();
  return shown;
}

const publish = (wrapper: VueWrapper) => wrapper.find("[data-test=publish]");
const withdraw = (wrapper: VueWrapper) => wrapper.find("[data-test=withdraw]");
/** A click as the browser counts it: the second of a double click has `detail` 2. */
async function click(button: { element: Element }, detail = 1): Promise<void> {
  button.element.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail }));
  await flushPromises();
}
const points = (wrapper: VueWrapper) => wrapper.findAll("[data-test=seen] li").map((one) => one.text());
const entryIs = (changes: Partial<SourceDetail>) => vi.spyOn(api, "getSource").mockResolvedValue(detail(changes));

beforeEach(() => {
  vi.restoreAllMocks();
  entryIs({ rights_status: "unklar", provenance: "upload", mine: true });
  vi.spyOn(api, "listDocuments").mockResolvedValue([]);
  as("redaktion");
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  clearSession();
  document.body.innerHTML = "";
});

describe("a revision that is not published", () => {
  const IRI = "https://example.org/kk/doc/x";
  const SECOND = { ...FROZEN, id: "d2", iri: IRI, revision: 2 };
  const revision = (changes: Partial<CurriculumDocument>) => documentOf({ ...FROZEN, iri: IRI, ...changes });

  it("does not hide another of its IRI that is: every account goes on reading that one", async () => {
    vi.spyOn(api, "listDocuments").mockResolvedValue([revision({ id: "d1", published_at: PUBLISHED.published_at })]);
    const wrapper = await section(SECOND);

    expect(wrapper.text()).toContain("Diese Revision ist nicht freigegeben: Nur du und die Redaktion sehen sie.");
    expect(wrapper.get("[data-test=other-revision]").text()).toBe("Freigegeben ist Revision 1: Die kann jedes Konto lesen.");
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it.each([
    ["another IRI's", { id: "d3", iri: "https://example.org/kk/doc/y", published_at: PUBLISHED.published_at }],
    ["one not published either", { id: "d1" }],
  ])("names no other: %s", async (_what, other) => {
    vi.spyOn(api, "listDocuments").mockResolvedValue([revision(other)]);

    expect((await section(SECOND)).find("[data-test=other-revision]").exists()).toBe(false);
  });

  it("is told so once it is taken back, though the others do not load", async () => {
    vi.spyOn(api, "withdrawDocument").mockResolvedValue(undefined);
    const others = vi.spyOn(api, "listDocuments").mockResolvedValue([revision({ id: "d1", published_at: PUBLISHED.published_at })]);
    const wrapper = await section({ ...PUBLISHED, ...SECOND });
    expect(others).not.toHaveBeenCalled();
    expect(wrapper.find("[data-test=other-revision]").exists()).toBe(false);

    await click(withdraw(wrapper));
    const [now] = wrapper.emitted("changed")!.at(-1) as [CurriculumDocument];
    await wrapper.setProps({ document: now });
    await flushPromises();
    expect(wrapper.get("[data-test=other-revision]").text()).toContain("Revision 1");

    others.mockRejectedValue(new ApiError("network", 0));
    shown?.unmount();
    const again = await section(SECOND);
    expect(again.find("[role=alert]").exists()).toBe(false);
    expect(again.text()).toContain("Diese Revision ist nicht freigegeben");
  });
});

describe("publishing a frozen curriculum", () => {
  it("says before publishing what others will see", async () => {
    const wrapper = await section();

    const words = wrapper.text();
    expect(words).toContain("Beim Rechtestatus „ungeklärt“ sehen andere Gliederung und Angaben, nicht den Wortlaut.");
    expect(points(wrapper).slice(1)).toEqual([
      "Auch was noch nicht geprüft ist, sehen andere; nur Verworfenes nicht.",
      "Von der Deutung sehen andere nur, was bestätigt ist.",
      "Der Rechtestatus steht an der Quelle. Wird er dort geändert, gilt das auch für diese Freigabe.",
    ]);
    // the button says no more than its name: who comes to it by keyboard hears them too
    expect(publish(wrapper).attributes("aria-describedby")).toBe(wrapper.get("[data-test=seen]").attributes("id"));
    // to the form that sets the rights status, there for the editors
    expect(wrapper.get("a").attributes("href")).toBe("/quellen/s1#source-rights");
    expect(wrapper.get("a").text()).toBe(t("documents.page.publication.toRights"));
    // said ahead of the button
    const button = publish(wrapper).element;
    expect(wrapper.get("[data-test=seen]").element.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it.each([
    ["geschuetzt", "nicht den Wortlaut"],
    ["amtlich", "und Wortlaut"],
    ["offen_lizenziert", "und Wortlaut"],
  ] as const)("says it by the rights of the source: %s", async (rights_status, words) => {
    entryIs({ rights_status, mine: true });

    expect((await section()).get("[data-test=seen]").text()).toContain(words);
  });

  // with open rights the blocks of the whole file are told, whoever's it is (backend app/api/document_blocks.py)
  it.each([
    ["the register's", { provenance: "vergleichsdatensatz-v62.493", mine: false }, "Auch den vollständigen Text der Quelldatei"],
    ["their own", { provenance: "upload", mine: true }, "Auch den vollständigen Text der Datei, die du selbst eingebracht hast,"],
    ["their own from an address", { provenance: "url", mine: true }, "Auch den vollständigen Text der Datei, die du selbst eingebracht hast,"],
  ] as const)("says with open rights that others may read the whole file: %s", async (_whose, entry, words) => {
    entryIs({ rights_status: "amtlich", ...entry });

    const said = points(await section());

    expect(said).toHaveLength(5);
    expect(said[3]).toBe(`${words} können andere lesen, falls die Administration ihn nicht sperrt.`);
  });

  it("reads the rights again where they changed meanwhile, says so, and publishes nothing by itself", async () => {
    const now = vi.spyOn(performance, "now").mockReturnValue(10_000);
    const sent = vi.spyOn(api, "publishDocument").mockRejectedValue(new ApiError("server", 409, "rights_changed"));
    const wrapper = await section();
    const reading = deferred<SourceDetail>();
    vi.spyOn(api, "getSource").mockReturnValue(reading.promise);

    await click(publish(wrapper));
    expect(sent).toHaveBeenCalledExactlyOnceWith("d1", "unklar");
    expect(publish(wrapper).exists()).toBe(false); // nothing to agree to before it is known
    reading.resolve(detail({ rights_status: "amtlich", mine: true }));
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.publication.publishFailed"));
    expect(wrapper.emitted("rights")).toHaveLength(1); // the page's other word on them is old too
    expect(points(wrapper)[0]).toContain("und Wortlaut");
    expect(document.activeElement).toBe(wrapper.get("h2").element);
    await click(publish(wrapper), 2); // the rest of a double click
    expect(sent).toHaveBeenCalledTimes(1);

    now.mockReturnValue(20_000);
    await click(publish(wrapper));
    expect(sent).toHaveBeenLastCalledWith("d1", "amtlich");
  });

  // the browser's repeat of a lost PUT, the rights changed between the two: the first one published
  it("says published where the refusal for changed rights is of a repeat, and reads the rights again", async () => {
    vi.spyOn(api, "publishDocument").mockRejectedValue(new ApiError("server", 409, "rights_changed"));
    const now = documentOf(PUBLISHED);
    vi.spyOn(api, "getDocument").mockResolvedValue(now);
    const wrapper = await section();

    await click(publish(wrapper));

    expect(wrapper.emitted("changed")).toEqual([[now]]);
    expect(wrapper.emitted("rights")).toHaveLength(1);
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(wrapper.get("[role=status]").text()).toBe(t("documents.page.publication.publishedSaid"));
  });

  it.each([
    ["published", FROZEN, "publishDocument", publish, withdraw, "Freigegeben am"],
    ["not taken back", PUBLISHED, "withdrawDocument", withdraw, withdraw, "Freigegeben am"],
  ] as const)("says again how it stands once the page has read the document anew: %s", async (_what, before, asked, button, next, words) => {
    vi.spyOn(api, asked).mockRejectedValue(new ApiError("network", 0));
    vi.spyOn(api, "getDocument").mockRejectedValue(new ApiError("network", 0));
    entryIs({ rights_status: "unklar", provenance: "upload", mine: asked === "publishDocument" });
    const wrapper = await section(before);
    await click(button(wrapper));
    expect(wrapper.get("[role=alert]").text()).toContain("ist nicht bekannt");
    expect(next(wrapper).exists()).toBe(false);
    expect(wrapper.text()).not.toContain("danach"); // of a button that is not there

    await wrapper.setProps({ document: documentOf(PUBLISHED) });

    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(wrapper.text()).toContain(words);
    expect(next(wrapper).exists()).toBe(true);
  });

  it("offers no publishing where the changed rights could not be read again", async () => {
    vi.spyOn(api, "publishDocument").mockRejectedValue(new ApiError("server", 409, "rights_changed"));
    const wrapper = await section();
    vi.spyOn(api, "getSource").mockRejectedValue(new ApiError("network", 0));

    await click(publish(wrapper));

    expect(publish(wrapper).exists()).toBe(false);
    expect(wrapper.text()).toContain(t("documents.page.source.failed"));
  });

  it("takes no click at the button that came in the other's place", async () => {
    const now = vi.spyOn(performance, "now").mockReturnValue(10_000);
    vi.spyOn(api, "withdrawDocument").mockResolvedValue(undefined);
    const sent = vi.spyOn(api, "publishDocument").mockResolvedValue(documentOf(PUBLISHED));
    const wrapper = await section(PUBLISHED);

    await click(withdraw(wrapper));
    await wrapper.setProps({ document: documentOf(FROZEN) });
    await flushPromises();
    await click(publish(wrapper), 2); // a double click, as the browser counts it
    await click(publish(wrapper)); // or counted anew, the button being another
    expect(sent).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(wrapper.get("h2").element);

    now.mockReturnValue(20_000);
    await click(publish(wrapper), 2);
    expect(sent).not.toHaveBeenCalled();
    await click(publish(wrapper));
    expect(sent).toHaveBeenCalledTimes(1);
  });

  it("sends nothing for a key held down", async () => {
    const wrapper = await section();
    const held = new KeyboardEvent("keydown", { key: "Enter", repeat: true, bubbles: true, cancelable: true });
    publish(wrapper).element.dispatchEvent(held);

    expect(held.defaultPrevented).toBe(true);
  });

  it("publishes, hands the document on and says it, the keyboard at the heading", async () => {
    const done = documentOf(PUBLISHED);
    const answer = deferred<CurriculumDocument>();
    const sent = vi.spyOn(api, "publishDocument").mockReturnValue(answer.promise);
    const wrapper = await section();
    (publish(wrapper).element as HTMLElement).focus();

    await publish(wrapper).trigger("click");
    await publish(wrapper).trigger("click"); // pressed again while it is sent
    expect(publish(wrapper).attributes("aria-disabled")).toBe("true");
    answer.resolve(done);
    await flushPromises();
    expect(sent).toHaveBeenCalledExactlyOnceWith("d1", "unklar");
    expect(wrapper.emitted("changed")).toEqual([[done]]);
    await wrapper.setProps({ document: done });
    await flushPromises();

    expect(wrapper.text()).toContain("Freigegeben am 04.11.2026");
    expect(wrapper.get("[role=status]").text()).toBe(t("documents.page.publication.publishedSaid"));
    expect(publish(wrapper).exists()).toBe(false);
    expect(document.activeElement).toBe(wrapper.get("h2").element);
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("takes the publication back without asking, as it can be given again", async () => {
    const sent = vi.spyOn(api, "withdrawDocument").mockResolvedValue(undefined);
    const wrapper = await section(PUBLISHED);

    await withdraw(wrapper).trigger("click");
    await flushPromises();

    expect(sent).toHaveBeenCalledExactlyOnceWith("d1");
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(wrapper.emitted("changed")).toEqual([[expect.objectContaining({ id: "d1", published_at: null })]]);
    expect(wrapper.get("[role=status]").text()).toBe(t("documents.page.publication.withdrawnSaid"));
  });

  it("offers no publishing of an import from MEM-Schule, nor of another account's upload", async () => {
    const mem = { attribution: "", licence: "", licence_url: "", source_name: null, source_url: null } as unknown as CurriculumDocument["mem"];
    expect((await section({ ...FROZEN, mem })).find("h2").exists()).toBe(false);
    expect(api.getSource).not.toHaveBeenCalled();
    shown?.unmount();

    for (const provenance of ["upload", "url"] as const) {
      entryIs({ provenance, mine: false });
      const wrapper = await section();
      expect(publish(wrapper).exists()).toBe(false);
      expect(wrapper.text()).toContain("Die Quelle gehört einem anderen Konto. Freigeben kann nur, wem sie gehört, mit Redaktionsrolle.");
      wrapper.unmount();
    }

    // an entry of the register's own belongs to nobody
    entryIs({ provenance: "vergleichsdatensatz-v62.493", mine: false });
    expect(publish(await section()).exists()).toBe(true);
  });

  it("offers nothing on a draft", async () => {
    expect((await section({ frozen_at: null })).find("h2").exists()).toBe(false);
  });

  it("lets an editor take back what another account published", async () => {
    entryIs({ mine: false });

    expect(withdraw(await section(PUBLISHED)).exists()).toBe(true);
  });

  it("calls no file of another editor's their own", async () => {
    entryIs({ rights_status: "amtlich", provenance: "upload", mine: false });

    expect(points(await section(PUBLISHED))[3]).toContain("Text der Quelldatei");
  });

  it("offers taking it back by the server's word alone, and says else whose it is", async () => {
    as("nutzer");
    const wrapper = await section({ ...PUBLISHED, own: true, may_withdraw: false });

    expect(withdraw(wrapper).exists()).toBe(false);
    expect(wrapper.text()).toContain("Zurücknehmen kann die Freigabe nur die Redaktion.");
  });

  it("says who sees it while it is not published", async () => {
    expect((await section({ ...FROZEN, own: true })).text()).toContain("Nur du und die Redaktion sehen sie.");
    shown?.unmount();
    expect((await section({ ...FROZEN, own: false })).text()).toContain("Nur die Redaktion sieht sie, und das Konto, dem sie gehört.");
  });

  it("treats an entry the account does not see as an answer: nothing to try again, nothing to publish", async () => {
    vi.spyOn(api, "getSource").mockRejectedValue(new ApiError("server", 404, "no_source"));
    const wrapper = await section();

    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(wrapper.text()).toContain(t("documents.page.source.hidden"));
    expect(publish(wrapper).exists()).toBe(false);
  });

  it("lets the owner without the editors' role take it back, not publish it", async () => {
    as("nutzer");
    const wrapper = await section({ ...PUBLISHED, own: true });
    expect(withdraw(wrapper).exists()).toBe(true);
    expect(wrapper.get("a").attributes("href")).toBe("/quellen/s1"); // the rights are not theirs to set
    await wrapper.setProps({ document: documentOf({ ...FROZEN, own: true }) });

    expect([publish(wrapper).exists(), withdraw(wrapper).exists()]).toEqual([false, false]);
  });

  // backend app/api/publication.py: what an account brought in is published by that account alone, as an editor
  it("tells the owner of an upload that only they can publish it, with the editors' role; of the register's, the editors", async () => {
    as("nutzer");
    const own = await section({ ...FROZEN, own: true });
    expect(own.text()).toContain("Die Quelle hast du selbst eingebracht. Freigeben kannst deshalb nur du, und nur mit der Redaktionsrolle.");
    expect(own.text()).not.toContain(t("documents.page.publication.byEditors"));
    own.unmount();

    entryIs({ provenance: "vergleichsdatensatz-v62.493", mine: false });
    expect((await section({ ...FROZEN, own: true })).text()).toContain("Freigeben kann ihn die Redaktion.");
  });

  it.each([
    ["who has the editors' role no more", "nutzer", { mine: true }, "Ohne die Redaktionsrolle kannst du ihn danach nicht wieder freigeben."],
    ["an editor, of another account's upload", "redaktion", { mine: false }, "Wieder freigeben kann ihn danach nur, wem die Quelle gehört, mit Redaktionsrolle."],
  ] as const)("says before taking it back that the step has no way back: %s", async (_who, role, entry, words) => {
    as(role);
    entryIs({ provenance: "upload", ...entry });
    const wrapper = await section({ ...PUBLISHED, own: entry.mine });

    expect(wrapper.text()).toContain(words);
    const said = withdraw(wrapper).attributes("aria-describedby")?.split(" ").map((id) => document.getElementById(id)?.textContent?.trim());
    expect(said).toContain(words);
  });

  it("says nothing of that to who may publish it again", async () => {
    expect((await section({ ...PUBLISHED, own: true })).text()).not.toMatch(/danach n/);
  });

  // the answer lost, the change may have been made
  it.each([
    ["published", FROZEN, PUBLISHED, "publishDocument", publish, "publishedSaid"],
    ["taken back", PUBLISHED, FROZEN, "withdrawDocument", withdraw, "withdrawnSaid"],
  ] as const)("reads the document again where the answer was lost, and says it is %s", async (_what, before, after, asked, button, words) => {
    vi.spyOn(api, asked).mockRejectedValue(new ApiError("network", 0));
    const now = documentOf(after);
    vi.spyOn(api, "getDocument").mockResolvedValue(now);
    const wrapper = await section(before);

    await click(button(wrapper));

    expect(wrapper.emitted("changed")).toEqual([[now]]);
    expect(wrapper.find("[role=alert]").exists()).toBe(false);
    expect(wrapper.get("[role=status]").text()).toBe(t(`documents.page.publication.${words}`));
  });

  it("says that it is not published where the document read again says so, and that it is not known where it cannot be read", async () => {
    vi.spyOn(api, "publishDocument").mockRejectedValue(new ApiError("server", 502));
    const read = vi.spyOn(api, "getDocument").mockResolvedValue(documentOf(FROZEN));
    const wrapper = await section();
    await click(publish(wrapper));
    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.publication.publishFailed"));

    read.mockRejectedValue(new ApiError("network", 0));
    await click(publish(wrapper));
    expect(wrapper.get("[role=alert]").text()).toBe("Ob der Lehrplan freigegeben ist, ist nicht bekannt. Lade die Seite neu und sieh nach.");
    // nothing beside it that says it is, or is not
    expect(wrapper.text()).not.toContain("Der Lehrplan ist nicht freigegeben");
    expect(publish(wrapper).exists()).toBe(false);
    expect(document.activeElement).toBe(wrapper.get("h2").element);
    expect(wrapper.emitted("changed")).toBeUndefined();
  });

  it("is none of another account's that only reads", async () => {
    as("nutzer");
    const wrapper = await section({ ...PUBLISHED, own: false, may_edit: false, may_withdraw: false });

    expect(wrapper.find("h2").exists()).toBe(false);
    expect(api.getSource).not.toHaveBeenCalled();
  });

  it.each([
    ["not_frozen", () => "Freigeben lässt sich nur ein festgeschriebenes Dokument."],
    ["private_entry", () => refusalText("private_entry")],
    ["mem_not_published", () => refusalText("mem_not_published")],
    ["not_editor", () => refusalText("not_editor")],
  ])("says a refusal in the page's own words: %s", async (code, words) => {
    vi.spyOn(api, "publishDocument").mockRejectedValue(new ApiError("server", 409, code));
    const wrapper = await section();

    await publish(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(words());
    expect(wrapper.emitted("changed")).toBeUndefined();
    expect(publish(wrapper).attributes("aria-disabled")).toBeUndefined();
  });

  it("says a withdrawal that did not go through", async () => {
    vi.spyOn(api, "withdrawDocument").mockRejectedValue(new ApiError("server", 429));
    const wrapper = await section(PUBLISHED);

    await withdraw(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.publication.withdrawFailed"));
    expect(await violations(wrapper.html())).toEqual([]);
  });

  it("offers the button only once it is known what others will see, and reads that again where it did not come", async () => {
    const answer = deferred<SourceDetail>();
    vi.spyOn(api, "getSource").mockReturnValueOnce(answer.promise);
    const wrapper = await section();
    expect(wrapper.text()).toContain(t("documents.page.publication.loading"));
    expect(publish(wrapper).exists()).toBe(false);

    answer.reject(new ApiError("network", 0));
    await flushPromises();
    expect(wrapper.get("[role=alert]").text()).toContain(t("documents.page.source.failed"));
    expect(await violations(wrapper.html())).toEqual([]);

    await wrapper.get("[role=alert] button").trigger("click");
    await flushPromises();
    expect(publish(wrapper).exists()).toBe(true);
  });
});
