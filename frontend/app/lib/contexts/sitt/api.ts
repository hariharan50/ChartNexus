import { apiFetch } from '$shared/api/client';
import type { SittOverview, SittSnapshot } from './types';

/** Header, feed dots and macro ticker in one read. Any signed-in user. */
export function getSittOverview(fetcher?: typeof fetch): Promise<SittOverview> {
  return apiFetch<SittOverview>({ url: '/sitt/overview', fetcher });
}

/** Every module and the Level Ladder for one index. Computed from stored inputs only. */
export function getSittSnapshot(underlying: string, fetcher?: typeof fetch): Promise<SittSnapshot> {
  return apiFetch<SittSnapshot>({
    url: `/sitt/snapshot?underlying=${encodeURIComponent(underlying)}`,
    fetcher
  });
}
