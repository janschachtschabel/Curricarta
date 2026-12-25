// A change whose answer did not come - the connection went, or a server on the way gave up - may have been made all
// the same (browser trial, I5): "it was not saved" would be a guess. The page reads again and says how it stands.
import { ApiError } from "@/api";

export function answerLost(error: unknown): boolean {
  return error instanceof ApiError && (error.kind === "network" || error.status >= 500);
}
