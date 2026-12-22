"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { FolderPlus, Loader2, Mic, Search, SlidersHorizontal, Upload, X } from "lucide-react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { Modal } from "@/components/Modal";
import { Notice } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { RecordingCard } from "@/components/RecordingCard";
import { UploadDialog } from "@/components/UploadDialog";
import { ApiError, api } from "@/lib/api";
import type { Folder, RecordingListItem } from "@/lib/types";

const DURATION_FILTERS = [
  { value: "", label: "Any length" },
  { value: "short", label: "Under 2 minutes" },
  { value: "medium", label: "2 – 10 minutes" },
  { value: "long", label: "Over 10 minutes" },
];

const STATUS_FILTERS = [
  { value: "", label: "Any status" },
  { value: "completed", label: "Ready" },
  { value: "processing", label: "Processing" },
  { value: "queued", label: "Queued" },
  { value: "failed", label: "Failed" },
];

const SORTS = [
  { value: "newest", label: "Newest first" },
  { value: "oldest", label: "Oldest first" },
  { value: "longest", label: "Longest first" },
  { value: "shortest", label: "Shortest first" },
  { value: "title", label: "Title A–Z" },
];

export default function LibraryPage() {
  return (
    <AppShell>
      <LibraryContent />
    </AppShell>
  );
}

function LibraryContent() {
  const router = useRouter();
  const [items, setItems] = useState<RecordingListItem[]>([]);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [duration, setDuration] = useState("");
  const [folderId, setFolderId] = useState("");
  const [status, setStatus] = useState("");
  const [sort, setSort] = useState("newest");
  const [showFilters, setShowFilters] = useState(false);

  const [uploadOpen, setUploadOpen] = useState(false);
  const [folderModalOpen, setFolderModalOpen] = useState(false);
  const [newFolderName, setNewFolderName] = useState("");
  const [folderBusy, setFolderBusy] = useState(false);
  const [folderError, setFolderError] = useState<string | null>(null);

  const [renaming, setRenaming] = useState<RecordingListItem | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [renameBusy, setRenameBusy] = useState(false);
  const [renameError, setRenameError] = useState<string | null>(null);

  const requestSeq = useRef(0);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(search.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  const loadFolders = useCallback(async () => {
    try {
      setFolders(await api.listFolders());
    } catch {
      // Folder list is optional for the library view.
    }
  }, []);

  const loadRecordings = useCallback(async () => {
    const seq = ++requestSeq.current;
    setError(null);
    try {
      const params: Record<string, string | number | undefined> = {
        q: debouncedSearch || undefined,
        date_from: dateFrom ? `${dateFrom}T00:00:00` : undefined,
        date_to: dateTo ? `${dateTo}T23:59:59` : undefined,
        folder_id: folderId || undefined,
        status: status || undefined,
        sort,
      };
      if (duration === "short") {
        params.max_duration = 120;
      } else if (duration === "medium") {
        params.min_duration = 120;
        params.max_duration = 600;
      } else if (duration === "long") {
        params.min_duration = 600;
      }
      const res = await api.listRecordings(params);
      if (seq === requestSeq.current) setItems(res);
    } catch (err) {
      if (seq === requestSeq.current) setError(err instanceof ApiError ? err.message : "Could not load recordings.");
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  }, [debouncedSearch, dateFrom, dateTo, duration, folderId, status, sort]);

  useEffect(() => {
    void loadFolders();
  }, [loadFolders]);

  useEffect(() => {
    setLoading(true);
    void loadRecordings();
  }, [loadRecordings]);

  // Poll while any listed recording is processing.
  useEffect(() => {
    const busy = items.some((r) => r.status === "queued" || r.status === "processing");
    if (!busy) return;
    const timer = window.setInterval(() => void loadRecordings(), 4000);
    return () => window.clearInterval(timer);
  }, [items, loadRecordings]);

  const activeFilterCount = useMemo(
    () => [dateFrom, dateTo, duration, folderId, status].filter(Boolean).length,
    [dateFrom, dateTo, duration, folderId, status],
  );

  const clearFilters = () => {
    setDateFrom("");
    setDateTo("");
    setDuration("");
    setFolderId("");
    setStatus("");
    setSort("newest");
  };

  const folderName = (id: string | null) => folders.find((f) => f.id === id)?.name;

  const createFolder = async () => {
    const name = newFolderName.trim();
    if (!name) return;
    setFolderBusy(true);
    setFolderError(null);
    try {
      await api.createFolder(name);
      setNewFolderName("");
      setFolderModalOpen(false);
      await loadFolders();
    } catch (err) {
      setFolderError(err instanceof ApiError ? err.message : "Could not create the folder.");
    } finally {
      setFolderBusy(false);
    }
  };

  const deleteFolder = async (folder: Folder) => {
    try {
      await api.deleteFolder(folder.id);
      if (folderId === folder.id) setFolderId("");
      await loadFolders();
      await loadRecordings();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the folder.");
    }
  };

  const openRename = (item: RecordingListItem) => {
    setRenaming(item);
    setRenameValue(item.title);
    setRenameError(null);
  };

  const submitRename = async () => {
    if (!renaming) return;
    const title = renameValue.trim();
    if (!title) {
      setRenameError("Give the recording a title.");
      return;
    }
    setRenameBusy(true);
    try {
      const updated = await api.updateRecording(renaming.id, { title });
      setItems((prev) => prev.map((i) => (i.id === updated.id ? { ...i, title: updated.title } : i)));
      setRenaming(null);
    } catch (err) {
      setRenameError(err instanceof ApiError ? err.message : "Could not rename the recording.");
    } finally {
      setRenameBusy(false);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="Library"
        title="All recordings"
        subtitle="Search every conversation by title or spoken words, filter by date and length, and keep things tidy with folders and tags."
        actions={
          <>
            <Link href="/live" className="btn btn-ghost">
              <Mic className="h-4 w-4" />
              Live recording
            </Link>
            <button type="button" className="btn btn-gold" onClick={() => setUploadOpen(true)}>
              <Upload className="h-4 w-4" />
              Upload audio
            </button>
          </>
        }
      />

      {/* Search + filters */}
      <div className="card mb-5 p-4">
        <div className="flex flex-col gap-3 md:flex-row md:items-center">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
            <input
              className="input pl-10"
              placeholder="Search titles, transcripts and summaries…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Search recordings"
            />
          </div>
          <div className="flex items-center gap-2">
            <select className="input w-auto" value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort recordings">
              {SORTS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              className={`btn btn-ghost ${showFilters ? "border-gold text-gold-strong" : ""}`}
              onClick={() => setShowFilters((v) => !v)}
              aria-expanded={showFilters}
            >
              <SlidersHorizontal className="h-4 w-4" />
              Filters
              {activeFilterCount > 0 && (
                <span className="flex h-5 min-w-5 items-center justify-center rounded-full bg-gold px-1 text-[0.65rem] font-semibold text-white">
                  {activeFilterCount}
                </span>
              )}
            </button>
          </div>
        </div>

        {showFilters && (
          <div className="animate-rise mt-4 grid gap-4 border-t border-line pt-4 sm:grid-cols-2 lg:grid-cols-5">
            <div>
              <label className="label" htmlFor="filter-from">From date</label>
              <input id="filter-from" type="date" className="input" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
            </div>
            <div>
              <label className="label" htmlFor="filter-to">To date</label>
              <input id="filter-to" type="date" className="input" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
            </div>
            <div>
              <label className="label" htmlFor="filter-duration">Duration</label>
              <select id="filter-duration" className="input" value={duration} onChange={(e) => setDuration(e.target.value)}>
                {DURATION_FILTERS.map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="filter-status">Status</label>
              <select id="filter-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
                {STATUS_FILTERS.map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="filter-folder">Folder</label>
              <select id="filter-folder" className="input" value={folderId} onChange={(e) => setFolderId(e.target.value)}>
                <option value="">All folders</option>
                {folders.map((folder) => (
                  <option key={folder.id} value={folder.id}>{folder.name}</option>
                ))}
              </select>
            </div>
            {activeFilterCount > 0 && (
              <div className="sm:col-span-2 lg:col-span-5">
                <button type="button" className="btn btn-subtle btn-sm" onClick={clearFilters}>
                  <X className="h-3.5 w-3.5" />
                  Clear filters
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Folders */}
      <div className="mb-6 flex flex-wrap items-center gap-2">
        <button
          type="button"
          className={`chip cursor-pointer transition-colors ${folderId === "" ? "chip-gold" : "hover:border-gold"}`}
          onClick={() => setFolderId("")}
        >
          All recordings
        </button>
        {folders.map((folder) => (
          <span
            key={folder.id}
            className={`chip transition-colors ${folderId === folder.id ? "chip-gold" : ""}`}
          >
            <button type="button" className="cursor-pointer" onClick={() => setFolderId(folder.id)}>
              {folder.name}
            </button>
            <button
              type="button"
              className="ml-0.5 cursor-pointer text-faint transition-colors hover:text-danger"
              onClick={() => void deleteFolder(folder)}
              aria-label={`Delete folder ${folder.name}`}
              title="Delete folder (recordings stay)"
            >
              <X className="h-3 w-3" />
            </button>
          </span>
        ))}
        <button
          type="button"
          className="chip cursor-pointer border-dashed transition-colors hover:border-gold hover:text-gold-strong"
          onClick={() => {
            setFolderError(null);
            setFolderModalOpen(true);
          }}
        >
          <FolderPlus className="h-3 w-3" />
          New folder
        </button>
      </div>

      {error && (
        <Notice tone="error" className="mb-5" action={
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => void loadRecordings()}>Retry</button>
        }>
          {error}
        </Notice>
      )}

      {/* Results */}
      {loading ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="skeleton h-52" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="card flex flex-col items-center justify-center px-6 py-14 text-center">
          <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-mist text-muted">
            <Search className="h-5 w-5" />
          </span>
          <p className="mt-4 font-medium text-ink">
            {debouncedSearch || activeFilterCount > 0 ? "No recordings match your search" : "Your library is empty"}
          </p>
          <p className="mt-1 max-w-sm text-sm text-muted">
            {debouncedSearch || activeFilterCount > 0
              ? "Try a different word, or clear the filters to see everything."
              : "Upload an audio file or record a live conversation to start building your library."}
          </p>
          {(debouncedSearch || activeFilterCount > 0) && (
            <button
              type="button"
              className="btn btn-ghost mt-5"
              onClick={() => {
                setSearch("");
                clearFilters();
              }}
            >
              Clear search and filters
            </button>
          )}
        </div>
      ) : (
        <>
          <p className="mb-3 text-xs text-faint">
            {items.length} recording{items.length === 1 ? "" : "s"}
            {debouncedSearch ? ` matching “${debouncedSearch}”` : ""}
          </p>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {items.map((item) => (
              <RecordingCard
                key={item.id}
                item={item}
                folderName={folderName(item.folder_id)}
                onDeleted={(id) => setItems((prev) => prev.filter((i) => i.id !== id))}
                onRename={openRename}
              />
            ))}
          </div>
        </>
      )}

      <UploadDialog
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onUploaded={(rec) => {
          setUploadOpen(false);
          router.push(`/recordings/${rec.id}`);
        }}
        folders={folders}
        defaultFolderId={folderId}
      />

      {/* New folder modal */}
      <Modal open={folderModalOpen} onClose={() => setFolderModalOpen(false)} title="New folder" subtitle="Group related recordings together.">
        <div className="space-y-4">
          {folderError && <Notice tone="error">{folderError}</Notice>}
          <div>
            <label className="label" htmlFor="folder-name">Folder name</label>
            <input
              id="folder-name"
              className="input"
              value={newFolderName}
              onChange={(e) => setNewFolderName(e.target.value)}
              placeholder="e.g. Client calls"
              maxLength={120}
              onKeyDown={(e) => {
                if (e.key === "Enter") void createFolder();
              }}
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn btn-ghost" onClick={() => setFolderModalOpen(false)} disabled={folderBusy}>
              Cancel
            </button>
            <button type="button" className="btn btn-gold" onClick={() => void createFolder()} disabled={folderBusy || !newFolderName.trim()}>
              {folderBusy && <Loader2 className="h-4 w-4 animate-spin" />}
              Create folder
            </button>
          </div>
        </div>
      </Modal>

      {/* Rename modal */}
      <Modal open={Boolean(renaming)} onClose={() => setRenaming(null)} title="Rename recording" subtitle="A clear title makes your library easier to search.">
        <div className="space-y-4">
          {renameError && <Notice tone="error">{renameError}</Notice>}
          <div>
            <label className="label" htmlFor="rename-title">Title</label>
            <input
              id="rename-title"
              className="input"
              value={renameValue}
              onChange={(e) => setRenameValue(e.target.value)}
              maxLength={300}
              onKeyDown={(e) => {
                if (e.key === "Enter") void submitRename();
              }}
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn btn-ghost" onClick={() => setRenaming(null)} disabled={renameBusy}>
              Cancel
            </button>
            <button type="button" className="btn btn-gold" onClick={() => void submitRename()} disabled={renameBusy || !renameValue.trim()}>
              {renameBusy && <Loader2 className="h-4 w-4 animate-spin" />}
              Save title
            </button>
          </div>
        </div>
      </Modal>
    </>
  );
}
