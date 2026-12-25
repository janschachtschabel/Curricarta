// The section of a document's occupation in its tests: opened, read by its words, pressed (DocumentOccupation.vue).
import { flushPromises, mount, type DOMWrapper, type VueWrapper } from "@vue/test-utils";
import { expect, vi } from "vitest";

import { ApiError } from "@/api";
import { isolate } from "@/bidi";
import DocumentOccupation from "@/components/DocumentOccupation.vue";
import { t } from "@/i18n/de";
import { clearSession, setSession } from "@/session";

import { describeViolations, violations } from "./axe";

export const CONFIRM = "Bestätigen";
export const REJECT = "Verwerfen";
export const BACK = "Zurücknehmen";
export const OTHER = "Anderen Beruf wählen";
export const CHOOSE = "Beruf wählen";
export const SOURCE = "© Statistik der Bundesagentur für Arbeit";
export const LOST = () => new ApiError("network", 0);
export const STALE = () => new ApiError("server", 409, "stale_revision", "English.", { stale: [] });

export type Part = Pick<VueWrapper, "findAll">;
let shown: VueWrapper | null = null;

export const editor = () => setSession({ id: "r", name: "Redaktion", roles: ["redaktion"] });
export const reader = () => setSession({ id: "x", name: "Lesend", roles: [] });

export async function open(): Promise<VueWrapper> {
  shown = mount(DocumentOccupation, { props: { documentId: "d1", refresh: 0 }, attachTo: document.body });
  await flushPromises();
  return shown;
}

export const inQuestion = (code: string) => t("occupations.nameAndCode", { name: isolate("Musterbauer/in"), code });
export const links = (wrapper: Part) => wrapper.findAll("[data-test=occupation]");
export const buttons = (wrapper: Part) => wrapper.findAll("button").map((one) => one.text());
export const said = (wrapper: VueWrapper) => wrapper.get("[data-test=occupation-status]").text();

export async function press(part: Part, words: string): Promise<void> {
  const found = part.findAll("button").find((one) => one.text() === words);
  expect(found, words).toBeDefined();
  (found as DOMWrapper<HTMLButtonElement>).element.focus();
  await found?.trigger("click");
  await flushPromises();
}

/** Looks a name up and takes the first by keyboard. */
export async function pick(wrapper: VueWrapper, words: string): Promise<void> {
  const input = wrapper.get<HTMLInputElement>("[role=combobox]");
  await input.setValue(words);
  await vi.advanceTimersByTimeAsync(300);
  await flushPromises();
  await input.trigger("keydown", { key: "ArrowDown" });
  await input.trigger("keydown", { key: "Enter" });
  await flushPromises();
}

export async function accessible(wrapper: VueWrapper): Promise<void> {
  vi.useRealTimers(); // axe waits by them
  const found = await violations(wrapper.html());
  expect(found, describeViolations(found)).toEqual([]);
}

/** Before each test: an editor, and the time between a word typed and its search under the test's hand. */
export function begin(): void {
  vi.restoreAllMocks();
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  editor();
}

export function end(): void {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
  document.body.innerHTML = "";
  clearSession();
}
