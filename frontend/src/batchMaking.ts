// The making of a batch, once (BatchStart.vue; plan M4v B5). Its answer may be lost with the batch made, and the
// browser repeats such a request by itself: so it is sent with a key, by which the server gives back the batch made
// before instead of another. The key belongs to what is asked for: sent again, that keeps it; another title, choice,
// sector or Land has another key.
import { ApiError, makeBatch, type BatchAsk } from "@/api";
import { requestKey } from "@/requestKey";

export function useBatchMaking() {
  /** By what was asked for since a batch was last made. */
  const keys = new Map<string, string>();

  /** The batch's id; else throws the refusal, or that no answer came: then the same may be sent again. */
  return async function make(ask: Omit<BatchAsk, "request_key">): Promise<string> {
    const contents = JSON.stringify(ask);
    const known = keys.get(contents);
    const key = known ?? requestKey();
    keys.set(contents, key);
    try {
      const { id, state } = await makeBatch({ request_key: key, ...ask });
      keys.clear();
      // made by the lost request, and cancelled since: it is not the one asked for now
      return known && state === "cancelled" ? await make(ask) : id;
    } catch (error) {
      if (error instanceof ApiError && error.code === "key_taken") keys.delete(contents);
      throw error;
    }
  };
}
