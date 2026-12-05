import { useQuery } from '@tanstack/react-query';
import { getSittOverview, getSittSnapshot } from './api';
import type { SittOverview, SittSnapshot } from './types';

/**
 * The server sweeps macro inputs every 15 minutes, so a 30-second poll is
 * plenty to pick up a new sweep promptly without re-reading the same rows.
 */
const REFETCH_MS = 30_000;

export const SITT_OVERVIEW_KEY = ['sitt', 'overview'] as const;

export function useSittOverviewQuery() {
  return useQuery<SittOverview>({
    queryKey: SITT_OVERVIEW_KEY,
    queryFn: () => getSittOverview(),
    refetchInterval: REFETCH_MS,
    retry: 2,
    placeholderData: (previous) => previous
  });
}

export const sittSnapshotKey = (underlying: string) => ['sitt', 'snapshot', underlying] as const;

/** Modules change at most once per 15-minute sweep; a minute's poll is plenty. */
export function useSittSnapshotQuery(underlying: string) {
  return useQuery<SittSnapshot>({
    queryKey: sittSnapshotKey(underlying),
    queryFn: () => getSittSnapshot(underlying),
    refetchInterval: 60_000,
    retry: 2,
    placeholderData: (previous) => (previous?.underlying === underlying ? previous : undefined)
  });
}
