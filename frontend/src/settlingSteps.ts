// One request of the editors' passes (plan M4 A2; settlingCheck.ts, settlingFreeze.ts), ended for sure: a refusal
// stops its row; a lost answer is settled by reading how things stand, and what was not done is sent once more - each
// request says what it was shown, so the server takes none that arrives late for something new. Nothing is sent a
// third time. Where it cannot be read either the row's end is not known.
import { ApiError, listSettling, type SettlingRow } from "@/api";
import { answerLost } from "@/answerLost";
import { t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";

/** How a row ended; `signedOut`, `notEditor` and `unknown` end the pass as well. */
export type RowEnd =
  | { end: "done" }
  | { end: "stopped"; notice: Notice }
  | { end: "unknown"; notice: Notice }
  | { end: "signedOut" | "notEditor"; notice: Notice };
export type RowStop = Exclude<RowEnd, { end: "done" }>;

/** What a reading shows of a request without an answer: made, not made, or neither, the row being another by now. */
export type Standing<T> = { made: T } | "not" | "changed";

/** Thrown out of the steps of a row to its end. */
export class Stopped extends Error {
  constructor(
    readonly why: RowStop,
    /** The error that stopped it, for who tells more of it. */
    readonly error?: unknown,
  ) {
    super(`row ${why.end}`);
    this.name = "Stopped";
  }
}

const isSignedOut = (error: unknown): boolean => error instanceof ApiError && error.kind === "unauthorized";
const isNoEditor = (error: unknown): boolean => error instanceof ApiError && error.code === "not_editor";

function stoppedBy(error: unknown, failed: string): Stopped {
  const end = isSignedOut(error) ? "signedOut" : isNoEditor(error) ? "notEditor" : "stopped";
  return new Stopped({ end, notice: failureNotice(error, failed) }, error);
}

/**
 * `send`, and what it brought. `read`: how things stand after a lost answer. `already`: what a refusal shows was made
 * before, by the browser's own repeat of the request; null where it shows nothing of that.
 */
export async function forSure<T>(
  send: () => Promise<T>,
  read: () => Promise<Standing<T>>,
  failed: string,
  already: (error: ApiError) => T | null = () => null,
): Promise<T> {
  for (let again = false; ; again = true) {
    try {
      return await send();
    } catch (error) {
      const made = error instanceof ApiError ? already(error) : null;
      if (made !== null) return made;
      // refused the second time, the first may have been made after the reading
      if (isSignedOut(error) || !(answerLost(error) || again)) throw stoppedBy(error, failed);
      let stands: Standing<T>;
      try {
        stands = await read();
      } catch (unread) {
        if (isSignedOut(unread) || isNoEditor(unread)) throw stoppedBy(unread, failed);
        throw new Stopped({ end: "unknown", notice: failureNotice(unread, t("settling.pass.unknown")) }, error);
      }
      if (typeof stands === "object") return stands.made;
      if (stands === "changed") throw new Stopped({ end: "stopped", notice: { text: t("settling.pass.changed"), failed: true } }, error);
      if (again) throw stoppedBy(error, failed);
    }
  }
}

/** The row as it stands now; null where it is on the list no more. */
export async function rowNow(id: string): Promise<SettlingRow | null> {
  const { entries } = await listSettling({ documents: [id], proposals: false });
  return entries.find((row) => row.id === id) ?? null;
}
