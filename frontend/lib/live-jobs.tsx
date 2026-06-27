"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import { apiBase, refreshJwtCookie } from "@/lib/api-client";
import type { JobStatus } from "@/lib/types";

/** Live status/stage/progress for a single job, streamed from the backend SSE feed. */
export type LiveSlice = { status: JobStatus; stage: string | null; progress: number | null };
/** Map of ``job_id -> LiveSlice`` — the payload shape of each SSE message. */
export type LiveSnapshot = Record<string, LiveSlice>;
export type ConnectionState = "connecting" | "open" | "reconnecting";

type Listener = () => void;

const EMPTY: LiveSnapshot = {};
const MAX_BACKOFF_MS = 15_000;

/**
 * A tiny external store wrapping a single `EventSource` to `GET /jobs/events`.
 *
 * The backend emits one `{ job_id: { status, stage } }` object whenever anything changes.
 * Leaf components subscribe to just their own job slice via {@link useLiveStatus}, so a single
 * status change re-renders only that badge — never the whole list. Slice object identity is
 * kept stable across messages when a job's status/stage is unchanged, which is what lets
 * `useSyncExternalStore` bail out of re-rendering untouched rows.
 */
class LiveJobsStore {
  private snapshot: LiveSnapshot = EMPTY;
  private slices = new Map<string, LiveSlice>();
  private conn: ConnectionState = "connecting";

  private globalListeners = new Set<Listener>();
  private keyListeners = new Map<string, Set<Listener>>();

  private es: EventSource | null = null;
  private closed = true;
  private attempt = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;

  // --- lifecycle ---------------------------------------------------------
  start(): void {
    this.closed = false;
    this.attempt = 0;
    void this.connect();
  }

  stop(): void {
    this.closed = true;
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    this.es?.close();
    this.es = null;
  }

  private async connect(): Promise<void> {
    if (this.closed) return;
    this.setConn(this.attempt === 0 ? "connecting" : "reconnecting");
    // The EventSource handshake carries no Authorization header, only the httpOnly cookie —
    // so refresh the short-lived `billing.jwt` before every (re)connect to avoid a 401.
    try {
      await refreshJwtCookie();
    } catch {
      /* connect anyway; a 401 just triggers another backoff cycle */
    }
    if (this.closed) return;

    const es = new EventSource(`${apiBase()}/jobs/events`, { withCredentials: true });
    this.es = es;

    es.onopen = () => {
      this.attempt = 0;
      this.setConn("open");
    };
    es.onmessage = (ev) => this.apply(ev.data);
    es.onerror = () => {
      es.close();
      if (this.es === es) this.es = null;
      if (this.closed) return;
      this.setConn("reconnecting");
      this.attempt = Math.min(this.attempt + 1, 6);
      const delay = Math.min(1000 * 2 ** (this.attempt - 1), MAX_BACKOFF_MS);
      this.timer = setTimeout(() => void this.connect(), delay);
    };
  }

  private apply(raw: string): void {
    let parsed: LiveSnapshot;
    try {
      parsed = JSON.parse(raw) as LiveSnapshot;
    } catch {
      return;
    }

    const next: LiveSnapshot = {};
    const changed: string[] = [];
    const seen = new Set<string>();

    for (const [id, slice] of Object.entries(parsed)) {
      seen.add(id);
      const prev = this.slices.get(id);
      if (
        prev &&
        prev.status === slice.status &&
        prev.stage === (slice.stage ?? null) &&
        prev.progress === (slice.progress ?? null)
      ) {
        next[id] = prev; // unchanged — keep the stable reference
      } else {
        const fresh: LiveSlice = {
          status: slice.status,
          stage: slice.stage ?? null,
          progress: slice.progress ?? null,
        };
        this.slices.set(id, fresh);
        next[id] = fresh;
        changed.push(id);
      }
    }
    for (const id of [...this.slices.keys()]) {
      if (!seen.has(id)) {
        this.slices.delete(id);
        changed.push(id);
      }
    }

    this.snapshot = next;
    this.emitGlobal();
    for (const id of changed) this.emitKey(id);
  }

  private setConn(state: ConnectionState): void {
    if (this.conn === state) return;
    this.conn = state;
    this.emitGlobal();
  }

  private emitGlobal(): void {
    for (const cb of this.globalListeners) cb();
  }

  private emitKey(id: string): void {
    const set = this.keyListeners.get(id);
    if (set) for (const cb of set) cb();
  }

  // --- useSyncExternalStore adapters ------------------------------------
  subscribe = (cb: Listener): (() => void) => {
    this.globalListeners.add(cb);
    return () => this.globalListeners.delete(cb);
  };
  getSnapshot = (): LiveSnapshot => this.snapshot;
  getConnection = (): ConnectionState => this.conn;

  subscribeKey(id: string): (cb: Listener) => () => void {
    return (cb: Listener) => {
      let set = this.keyListeners.get(id);
      if (!set) {
        set = new Set();
        this.keyListeners.set(id, set);
      }
      set.add(cb);
      return () => {
        const s = this.keyListeners.get(id);
        if (!s) return;
        s.delete(cb);
        if (s.size === 0) this.keyListeners.delete(id);
      };
    };
  }
  getSlice(id: string): LiveSlice | undefined {
    return this.snapshot[id];
  }
}

const LiveJobsContext = createContext<LiveJobsStore | null>(null);

/**
 * Mounts a single shared SSE connection for the authenticated area. Place high in the tree
 * (the `(app)` layout) so the stream persists across client navigations.
 */
export function LiveJobsProvider({ children }: { children: ReactNode }) {
  const [store] = useState(() => new LiveJobsStore());
  useEffect(() => {
    store.start();
    return () => store.stop();
  }, [store]);
  return <LiveJobsContext.Provider value={store}>{children}</LiveJobsContext.Provider>;
}

function useStore(): LiveJobsStore {
  const store = useContext(LiveJobsContext);
  if (!store) {
    throw new Error("useLive* hooks must be used within <LiveJobsProvider>.");
  }
  return store;
}

/** Subscribe to one job's live status/stage. Re-renders only when that job changes. */
export function useLiveStatus(jobId: string): LiveSlice | undefined {
  const store = useStore();
  // Memoise both callbacks on `jobId` so `useSyncExternalStore` keeps a single stable
  // subscription per row — without this, every parent re-render would unsubscribe and
  // resubscribe the store listener (one churn cycle per table row, per render).
  const subscribe = useCallback(
    (cb: Listener) => store.subscribeKey(jobId)(cb),
    [store, jobId],
  );
  const getSnapshot = useCallback(() => store.getSlice(jobId), [store, jobId]);
  return useSyncExternalStore(subscribe, getSnapshot, () => undefined);
}

/** Subscribe to the full live snapshot (e.g. to recompute aggregate stats or trigger refetch). */
export function useLiveSnapshot(): LiveSnapshot {
  const store = useStore();
  return useSyncExternalStore(store.subscribe, store.getSnapshot, () => EMPTY);
}

/** Subscribe to the SSE connection state for a live/offline indicator. */
export function useLiveConnection(): ConnectionState {
  const store = useStore();
  return useSyncExternalStore(
    store.subscribe,
    store.getConnection,
    () => "connecting" as const,
  );
}
