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
const PUBLISHED = { ...FROZEN, published_at: "2026-11-04T10:00:00Z" };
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
const entryIs = (changes: Partial<SourceDetail>) => vi.spyOn(api, "getSource").mockResolvedValue(detail(changes));

beforeEach(() => {
  vi.restoreAllMocks();
  entryIs({ rights_status: "unklar", provenance: "upload", mine: true });
  as("redaktion");
});

afterEach(() => {
  shown?.unmount();
  shown = null;
  clearSession();
  document.body.innerHTML = "";
});

describe("publishing a frozen curriculum", () => {
  it("says before publishing what others will see", async () => {
    const wrapper = await section();

    const words = wrapper.text();
    expect(words).toContain("Der Rechtestatus der Quelle ist „ungeklärt“: Andere sehen Gliederung und Angaben, nicht den Wortlaut.");
    expect(words).toContain("Von der Deutung sehen andere nur, was bestätigt ist.");
    expect(wrapper.get("a").attributes("href")).toBe("/quellen/s1");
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
    expect(sent).toHaveBeenCalledExactlyOnceWith("d1");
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

  it("lets the owner without the editors' role take it back, not publish it", async () => {
    as("nutzer");
    const wrapper = await section({ ...PUBLISHED, own: true });
    expect(withdraw(wrapper).exists()).toBe(true);
    await wrapper.setProps({ document: documentOf({ ...FROZEN, own: true }) });

    expect([publish(wrapper).exists(), withdraw(wrapper).exists()]).toEqual([false, false]);
    expect(wrapper.text()).toContain(t("documents.page.publication.byEditors"));
  });

  it("is none of another account's that only reads", async () => {
    as("nutzer");
    const wrapper = await section({ ...PUBLISHED, own: false, may_edit: false });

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
    vi.spyOn(api, "withdrawDocument").mockRejectedValue(new ApiError("network", 0));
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
