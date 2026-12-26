import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { t } from "@/i18n/de";
import { router } from "@/router";
import { clearSession, setSession } from "@/session";

import { gapsOf, rowOf } from "./settlingFixtures";
import { beginSettling, choose, endSettling, openSettling, press, server, settle } from "./settlingPage";

// A sign-in that ends in the middle, as the app takes it: the answer 401 drops the token and leads to the sign-in.
const EDITOR = { id: "a2", name: "Redakteurin", roles: ["redaktion" as const] };
type Page = Awaited<ReturnType<typeof openSettling>>;

let refused: string[] = [];
beforeEach(() => {
  beginSettling([rowOf("r1"), rowOf("r2"), gapsOf("g1")]);
  refused = [];
  vi.mocked(api.publishDocument).mockImplementation((id) => {
    refused.push(id);
    return api.apiFetch("/api/v1/documents/x/publication");
  });
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response("{}", { status: 401 }))));
});
afterEach(async () => {
  vi.unstubAllGlobals();
  await endSettling();
});

async function signedOutInThePass(): Promise<Page> {
  const page = await openSettling();
  await page.findAll("button").find((one) => one.text() === t("settling.row.edit"))!.trigger("click");
  const issuer = page.findAll("label").find((one) => one.text() === t("forms.required", { label: t("settling.row.issuer") }))!;
  await page.get(`[id="${issuer.attributes("for")}"]`).setValue("MSB");
  await choose(page, "Lehrplan r1", "Lehrplan r2");
  await press(page, "start-freeze");
  await press(page, "confirm");
  await vi.waitFor(() => expect(router.currentRoute.value.name).toBe("login"));
  await settle();
  return page;
}
async function signIn(account: typeof EDITOR): Promise<void> {
  setSession(account);
  api.setToken("synthetic-2");
  await router.push("/freigabe");
  await settle();
}

describe("a sign-in that ends in a pass", () => {
  it("leaves the result and what was written to the same account", async () => {
    const page = await signedOutInThePass();
    expect(refused).toEqual(["r1"]);
    await signIn(EDITOR);

    const results = page.get("[data-test=results]").text();
    expect(results).toContain(t("settling.results.freeze", { done: 0, total: 2 }));
    expect(results).toContain(t("settling.results.signedOut"));
    expect(results).toContain("Lehrplan r1");
    expect(results).toContain(t("settling.results.left", { count: 1 }));
    expect(page.text()).toContain(t("settling.restored", { count: 1 }));
    expect(page.text()).toContain("MSB");
    expect(page.findAll("[data-test=choose]:checked")).toHaveLength(0);
  });

  it("tells of words for a row that is not shown, and does not count what is typed since", async () => {
    const page = await signedOutInThePass();
    server.rows = [...Array.from({ length: 51 }, (_, at) => gapsOf(`n${at}`)), ...server.rows];
    await signIn(EDITOR);
    expect(page.text()).not.toContain("Lehrplan g1");
    expect(page.get("[data-test=restored]").text()).toBe(t("settling.restored", { count: 1 }));

    await page.findAll("button").find((one) => one.text() === t("settling.row.edit"))!.trigger("click");
    await page.get("[data-test=row-form] input[type=text]").setValue("Anders");
    expect(page.get("[data-test=restored]").text()).toBe(t("settling.restored", { count: 1 }));
    void router.push("/dokumente");
    await settle();
    expect(page.get("[role=dialog]").text()).toContain(t("settling.leave.drafts", { count: 2 }));
    await press(page, "cancel");
  });

  it("says so too where another request of the page lost it while a row was under way", async () => {
    let done = () => {};
    vi.mocked(api.freezeDocument).mockImplementationOnce(() => new Promise((resolve) => (done = () => resolve({} as api.CurriculumDocument))));
    const page = await openSettling();
    await choose(page, "Lehrplan r1", "Lehrplan r2");
    vi.mocked(api.publishDocument).mockResolvedValue({} as api.CurriculumDocument);
    await press(page, "start-freeze");
    await press(page, "confirm");
    await api.apiFetch("/api/v1/documents/x").catch(() => undefined);
    await vi.waitFor(() => expect(router.currentRoute.value.name).toBe("login"));
    done();
    await settle();
    await signIn(EDITOR);
    expect(page.get("[data-test=results]").text()).toContain(t("settling.results.freeze", { done: 1, total: 2 }));
    expect(page.get("[data-test=results]").text()).toContain(t("settling.results.signedOut"));
    expect(api.freezeDocument).toHaveBeenCalledTimes(1);
  });

  it("leaves nothing of it to another, nor to the first one after them", async () => {
    const page = await signedOutInThePass();
    await signIn({ ...EDITOR, id: "b7" });
    expect(page.find("[data-test=results]").exists()).toBe(false);
    expect(page.text()).not.toContain("MSB");

    await router.push("/anmelden");
    await signIn(EDITOR);
    expect(page.find("[data-test=results]").exists()).toBe(false);
  });
});

describe("a page left by its reader", () => {
  it("keeps nothing", async () => {
    const page = await openSettling();
    await router.push("/anmelden");
    api.clearToken();
    clearSession();
    await signIn(EDITOR);
    expect(page.text()).not.toContain(t("settling.restored", { count: 1 }));
  });
});
