// The making of a batch, once (BatchStart.vue; plan M4v B5). Its answer may be lost with the batch made, and the
// browser repeats such a request by itself: so the account's batches are read before it is sent, and where it failed
// that way they are read again - one that was not there before, of as many sources, is this one. Tried again after a
// lost answer, it is looked for first: it may have come late.
import { ApiError, listBatches, makeBatch, type Batch, type BatchAsk } from "@/api";
import { answerLost } from "@/answerLost";
import { sourceCount } from "@/batchWords";

/** No answer, and no list to look in: it may be made. */
export class MakingUnknown extends Error {}

export function useBatchMaking() {
  /** Of the one whose answer was lost: the batches there were before it, and how many sources it has. */
  let lost: { before: ReadonlySet<string>; sources: number } | null = null;

  const made = (batches: readonly Batch[], { before, sources }: NonNullable<typeof lost>) =>
    batches.find((batch) => batch.mine && !before.has(batch.id) && sourceCount(batch) === sources)?.id;

  /** The batch's id; else throws the refusal, or that it is not known. */
  return async function make(ask: BatchAsk): Promise<string> {
    const { batches } = await listBatches();
    const late = lost && made(batches, lost);
    if (late) return late;
    const sent = { before: new Set(batches.map(({ id }) => id)), sources: ask.source_ids.length };
    try {
      return (await makeBatch(ask)).id;
    } catch (error) {
      const noAnswer = answerLost(error);
      // refused as one too many: by the repeat of a request that took the last place
      if (!noAnswer && !(error instanceof ApiError && error.code === "too_many_batches")) throw error;
      if (noAnswer) lost = sent;
      const now = await listBatches().catch(() => null);
      const found = now && made(now.batches, sent);
      if (found) return found;
      throw noAnswer && !now ? new MakingUnknown() : error;
    }
  };
}
