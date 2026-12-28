"use client";

/**
 * Lightweight IndexedDB backup for live recording chunks so a browser crash or
 * accidental refresh never discards an ongoing conversation.
 */
const DB_NAME = "voxai_live_backup";
const STORE_NAME = "sessions";
// Older unscoped backups have no verifiable owner. Never assign them to a new login.

export type LiveBackupSession = {
  id: string;
  mimeType: string;
  title: string;
  language: string;
  targetLanguage: string;
  startedAt: string;
  chunks: Blob[];
};

function openDb(): Promise<IDBDatabase | null> {
  if (typeof window === "undefined" || !("indexedDB" in window)) return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const req = window.indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          db.createObjectStore(STORE_NAME, { keyPath: "id" });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

export async function startLiveBackup(userId: string, meta: Omit<LiveBackupSession, "id" | "chunks">): Promise<void> {
  const db = await openDb();
  if (!db) return;
  return new Promise((resolve) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).put({ id: userId, ...meta, chunks: [] });
    tx.oncomplete = () => {
      db.close();
      resolve();
    };
    tx.onerror = () => {
      db.close();
      resolve();
    };
  });
}

export async function appendLiveBackupChunk(userId: string, chunk: Blob): Promise<void> {
  const db = await openDb();
  if (!db) return;
  return new Promise((resolve) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    const store = tx.objectStore(STORE_NAME);
    const getReq = store.get(userId);
    getReq.onsuccess = () => {
      const record = getReq.result as LiveBackupSession | undefined;
      if (record) {
        record.chunks.push(chunk);
        store.put(record);
      }
    };
    tx.oncomplete = () => {
      db.close();
      resolve();
    };
    tx.onerror = () => {
      db.close();
      resolve();
    };
  });
}

export async function loadLiveBackup(userId: string): Promise<LiveBackupSession | null> {
  const db = await openDb();
  if (!db) return null;
  return new Promise((resolve) => {
    const tx = db.transaction(STORE_NAME, "readonly");
    const req = tx.objectStore(STORE_NAME).get(userId);
    req.onsuccess = () => {
      const val = req.result as LiveBackupSession | undefined;
      db.close();
      resolve(val && val.chunks && val.chunks.length > 0 ? val : null);
    };
    req.onerror = () => {
      db.close();
      resolve(null);
    };
  });
}

export async function clearLiveBackup(userId: string): Promise<void> {
  const db = await openDb();
  if (!db) return;
  return new Promise((resolve) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).delete(userId);
    tx.oncomplete = () => {
      db.close();
      resolve();
    };
    tx.onerror = () => {
      db.close();
      resolve();
    };
  });
}
