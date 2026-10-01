import { createHash } from "node:crypto";
import type { ReviewComment } from "../types/review.js";

interface CacheEntry {
  hash: string;
  comments: ReviewComment[];
}

const MAX_ENTRIES = 500;
const cache = new Map<string, CacheEntry>();

export function hashDiff(diff: string): string {
  return createHash("sha256").update(diff).digest("hex");
}

export function getCachedReview(key: string, currentHash: string): ReviewComment[] | null {
  const entry = cache.get(key);
  if (entry && entry.hash === currentHash) {
    return entry.comments;
  }
  return null;
}

export function setCachedReview(key: string, currentHash: string, comments: ReviewComment[]): void {
  if (cache.size >= MAX_ENTRIES) {
    const oldestKey = cache.keys().next().value;
    if (oldestKey) cache.delete(oldestKey);
  }
  cache.set(key, { hash: currentHash, comments });
}

export function clearPrCache(prKeyPrefix: string): void {
  for (const key of cache.keys()) {
    if (key.startsWith(prKeyPrefix)) {
      cache.delete(key);
    }
  }
}
