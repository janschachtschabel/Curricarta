// The page of a batch as the tests of it open, press and hear it.
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { vi } from "vitest";

import * as api from "@/api";
import type { BatchDetail, Role } from "@/api";
import { router } from "@/router";
import { setSession } from "@/session";
import BatchView from "@/views/BatchView.vue";

let shown: VueWrapper | null = null;
let clock = 0;

/** Fake timers, a clock the tests turn, and an editor signed in. */
export function beginBatchPage(roles: Role[] = ["redaktion"]): void {
  vi.useFakeTimers();
  vi.restoreAllMocks();
  clock = 10_000;
  vi.spyOn(performance, "now").mockImplementation(() => clock);
  setSession({ id: "0190-r", name: "Redaktion", roles });
}

export function endBatchPage(): void {
  shown?.unmount();
  shown = null;
  vi.useRealTimers();
}

/** Past the moment in which a button that came in another's place takes no press. */
export function settle(ms = 1000): void {
  clock += ms;
}

/** The page of the batch; each reading answers the next of `answers`, the last one again and again. */
export async function openBatch(...answers: (BatchDetail | Error)[]): Promise<VueWrapper> {
  const read = vi.spyOn(api, "getBatch").mockImplementation(() => reply(answers[answers.length - 1]));
  for (const answer of answers.slice(0, -1)) read.mockImplementationOnce(() => reply(answer));
  // the router's own first move names the page
  await router.replace("/");
  shown = mount(BatchView, { props: { id: "b1" }, global: { plugins: [router] }, attachTo: document.body });
  await flushPromises();
  settle();
  return shown;
}

/** A copy each time, as the server gives one. */
function reply(answer: BatchDetail | Error): Promise<BatchDetail> {
  return answer instanceof Error ? Promise.reject(answer) : Promise.resolve(structuredClone(answer));
}

export async function press(wrapper: VueWrapper, name: string, detail = 1): Promise<void> {
  const button = wrapper.get<HTMLButtonElement>(`[data-test=${name}]`).element;
  button.focus();
  button.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail }));
  await flushPromises();
}

export async function wait(ms: number): Promise<void> {
  await vi.advanceTimersByTimeAsync(ms);
  await flushPromises();
}

export const said = (wrapper: VueWrapper): string => wrapper.get("[data-test=batch-status]").text();
