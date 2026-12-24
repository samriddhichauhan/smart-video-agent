import type { TokenResponse } from "@/lib/types";

const KEEP_MS = 60_000;

/**
 * Refresh tokens are single-use, and the backend revokes the whole session if one is
 * reused. A page fires several requests at once, so everyone holding the same old token
 * must share one refresh. The result is kept briefly for requests already in flight.
 */
export function createRefresher(keepMs = KEEP_MS) {
  const pending = new Map<string, Promise<TokenResponse | null>>();

  return (token: string, refresh: () => Promise<TokenResponse | null>) => {
    const existing = pending.get(token);
    if (existing) return existing;

    const result = refresh();
    pending.set(token, result);
    result.then(
      () => {
        const timer = setTimeout(() => pending.delete(token), keepMs);
        (timer as { unref?: () => void }).unref?.();
      },
      () => pending.delete(token), // backend trouble: let the next request retry
    );
    return result;
  };
}
