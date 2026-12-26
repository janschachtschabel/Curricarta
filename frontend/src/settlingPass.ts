// The editors' passes over the rows they chose (plan M4 A2; SettlingView.vue): one row after the other, each ended
// before the next begins. A row that is refused stops by itself and the next goes on; without a session, for an account
// that is no editor any more, or where the connection went and nobody knows how the row stands, the pass ends. A row
// chosen no more by its turn is left out. Every row the pass touched is chosen no more: one that went through goes on
// anew, one that did not is read first, so that it says what changed, and is to be looked at.
import { onBeforeUnmount, ref, shallowRef } from "vue";

import { ApiError, getToken, type SettlingRow } from "@/api";
import { t } from "@/i18n/de";
import { failureNotice } from "@/notice";
import { fillAndCheck, type CheckEnd } from "@/settlingCheck";
import type { Pass } from "@/settlingChoice";
import { newWorkKey, type SettlingDraft } from "@/settlingDraft";
import { freezeAndPublish, publishRow, type FreezeEnd } from "@/settlingFreeze";
import type { SettlingList } from "@/settlingList";

/** A frozen row is published by itself, never with others. */
export type PassKind = Pass | "publish";

export interface RowResult {
  row: SettlingRow;
  end: CheckEnd | FreezeEnd;
}

export interface Running {
  pass: PassKind;
  done: number;
  total: number;
  /** The row under way. */
  now: SettlingRow;
  /** Told to end after it. */
  stopping: boolean;
}

export interface PassResult {
  pass: PassKind;
  /** Went through to the end. */
  done: number;
  total: number;
  /** Those that did not, and why. */
  stopped: RowResult[];
  /** Never begun: the pass ended before, or they were chosen no more. */
  left: number;
  /** Why it ended before its last row. */
  why: "signedOut" | "notEditor" | "unknown" | "stopped" | null;
}

/** How far it came; those frozen and not published are neither done nor as they were. */
export function resultText({ pass, done, total, stopped }: PassResult): string {
  const frozen = pass === "freeze" ? stopped.filter(({ end }) => "frozen" in end && end.frozen).length : 0;
  const words = t(`settling.results.${pass}`, { done, total });
  return frozen ? `${words} ${t("settling.results.frozenOnly", { count: frozen })}` : words;
}

/** An error of the page itself: nobody knows how the row stands, and the pass goes no further. */
function unforeseen(error: unknown): CheckEnd {
  return { end: "unknown", notice: failureNotice(error, t("settling.pass.unforeseen")) };
}

/** `before`: what a pass came to that an ended sign-in took from the page. */
export function useSettlingPass(list: SettlingList, before: PassResult | null = null) {
  const running = ref<Running | null>(null);
  const result = shallowRef<PassResult | null>(before);
  let busy = false; // from the first moment, before a row is under way
  let gone = false;
  let paused = false;
  let goOn = (): void => {};

  /** Nothing begins while the page asks whether to leave it. */
  const unpaused = (): Promise<void> | void => (paused && !gone ? new Promise((resolve) => (goOn = resolve)) : undefined);

  function pause(yes: boolean): void {
    paused = yes;
    if (!yes) goOn();
  }

  function stop(): void {
    if (running.value) running.value.stopping = true;
  }

  /** The row as it stands after its turn, with what is proposed only where that may be what changed; whether still signed in. */
  async function seeAgain(id: string, stopped: boolean): Promise<boolean> {
    try {
      await list.refresh([id], stopped);
      return true;
    } catch (error) {
      // the whole list is read at the end, and says it where that fails as well
      return !(error instanceof ApiError && error.kind === "unauthorized");
    }
  }

  async function over(pass: PassKind, rows: SettlingRow[], turn: (row: SettlingRow) => Promise<CheckEnd | FreezeEnd>): Promise<void> {
    if (busy || !rows.length) return;
    busy = true;
    list.hold(true);
    const told: PassResult = { pass, done: 0, total: rows.length, stopped: [], left: rows.length, why: null };
    result.value = null;
    list.say(t(`settling.pass.${pass}`, { done: 0, total: rows.length }));
    for (const row of rows) {
      await unpaused();
      if (gone) {
        told.why = getToken() === null ? "signedOut" : "stopped";
        break;
      }
      if (running.value?.stopping) {
        told.why = "stopped";
        break;
      }
      if (pass !== "publish" && !list.chosen.value.has(row.id)) continue;
      running.value = { pass, done: told.done, total: rows.length, now: row, stopping: false };
      told.left -= 1;
      const end = await turn(row).catch(unforeseen);
      if (end.end === "done") {
        list.choose(row.id, false);
        told.done += 1;
      } else told.stopped.push({ row, end });
      running.value = { ...running.value, done: told.done };
      const over = end.end !== "done" && end.end !== "stopped" ? end.end : null;
      const signedIn = over !== null || (await seeAgain(row.id, end.end !== "done"));
      if (end.end !== "done") list.mark(row.id, "exists" in end && end.exists ? { kind: "exists", work: end.exists } : { kind: "stopped" });
      if (over !== null) {
        told.why = over;
        break;
      }
      if (!signedIn) {
        told.why = "signedOut";
        break;
      }
    }
    running.value = null;
    busy = false;
    result.value = told;
    if (gone) return;
    list.hold(false);
    const words = resultText(told);
    if (told.why === "signedOut") list.say(words);
    else await list.read(words);
  }

  async function run(pass: Pass, rows: SettlingRow[]): Promise<void> {
    if (pass === "freeze") return over(pass, rows, freezeAndPublish);
    // as they are when it begins: what is sent is what stood in the row then
    const drafts = new Map<string, SettlingDraft>(rows.map((row) => [row.id, list.draftFor(row)]));
    const made = new Map<string, string>();
    return over(pass, rows, async (row) => {
      const draft = drafts.get(row.id) ?? list.draftFor(row);
      const key = newWorkKey(row, draft);
      const end = await fillAndCheck(row, draft, key === null ? undefined : made.get(key));
      if (key !== null && end.workId) made.set(key, end.workId);
      if (end.end === "done") list.dropDraft(row.id);
      return end;
    });
  }

  /** A frozen row published, asked about by itself. */
  const publish = (row: SettlingRow): Promise<void> => over("publish", [row], publishRow);

  onBeforeUnmount(() => {
    gone = true;
    goOn();
  });

  return { running, result, run, publish, stop, pause };
}

export type SettlingPassState = ReturnType<typeof useSettlingPass>;
