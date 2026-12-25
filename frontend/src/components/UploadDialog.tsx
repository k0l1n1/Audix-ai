"use client";

import { Vocabulary } from "@/components/Vocabulary";

import { useCallback, useRef, useState } from "react";
import { FileAudio, Loader2, UploadCloud } from "lucide-react";
import { ApiError, api } from "@/lib/api";
import { AUDIO_ACCEPT, LANGUAGES, TARGET_LANGUAGES } from "@/lib/format";
import type { Folder, Recording } from "@/lib/types";
import { Modal } from "./Modal";
import { Notice } from "./Notice";

export function UploadDialog({
  open,
  onClose,
  onUploaded,
  folders = [],
  defaultFolderId,
}: {
  open: boolean;
  onClose: () => void;
  onUploaded: (recording: Recording) => void;
  folders?: Folder[];
  defaultFolderId?: string;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [language, setLanguage] = useState("auto");
  const [targetLanguage, setTargetLanguage] = useState("");
  const [folderId, setFolderId] = useState(defaultFolderId || "");
  const [initialPrompt, setInitialPrompt] = useState("");
  const [dragOver, setDragOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reset = useCallback(() => {
    setFile(null);
    setTitle("");
    setLanguage("auto");
    setTargetLanguage("");
    setFolderId(defaultFolderId || "");
    setInitialPrompt("");
    setError(null);
    setBusy(false);
    setDragOver(false);
  }, [defaultFolderId]);

  const close = () => {
    if (busy) return;
    reset();
    onClose();
  };

  const chooseFile = (chosen: File | null) => {
    if (!chosen) return;
    setFile(chosen);
    setError(null);
    if (!title) {
      setTitle(chosen.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim());
    }
  };

  const submit = async () => {
    if (!file) {
      setError("Choose an audio file to upload.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const recording = await api.uploadRecording({
        file,
        title: title.trim() || undefined,
        language,
        targetLanguage: targetLanguage || undefined,
        folderId: folderId || undefined,
        initialPrompt: initialPrompt.trim() || undefined,
      });
      reset();
      onUploaded(recording);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed. Try again.");
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={close}
      title="Upload an audio recording"
      subtitle="Transcription, speakers, summary and action items start automatically."
    >
      <div className="space-y-4">
        {error && <Notice tone="error">{error}</Notice>}

        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            const dropped = e.dataTransfer.files?.[0];
            if (dropped) chooseFile(dropped);
          }}
          onClick={() => inputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") inputRef.current?.click();
          }}
          className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border border-dashed px-6 py-9 text-center transition-colors ${
            dragOver ? "border-gold bg-gold-soft" : "border-[#d7d3c7] bg-paper hover:border-gold hover:bg-gold-soft/40"
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept={AUDIO_ACCEPT}
            className="hidden"
            onChange={(e) => chooseFile(e.target.files?.[0] || null)}
          />
          {file ? (
            <>
              <FileAudio className="mb-2 h-7 w-7 text-gold" />
              <p className="text-sm font-medium text-ink">{file.name}</p>
              <p className="mt-1 text-xs text-muted">
                {(file.size / (1024 * 1024)).toFixed(2)} MB · click to choose another file
              </p>
            </>
          ) : (
            <>
              <UploadCloud className="mb-2 h-7 w-7 text-gold" />
              <p className="text-sm font-medium text-ink">Drop an audio file here, or click to browse</p>
              <p className="mt-1 text-xs text-muted">MP3, WAV, M4A, WebM, OGG or FLAC · up to 200 MB</p>
            </>
          )}
        </div>

        <div>
          <label className="label" htmlFor="upload-title">
            Title
          </label>
          <input
            id="upload-title"
            className="input"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Product sync with design"
            maxLength={300}
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor="upload-language">
              Spoken language
            </label>
            <select id="upload-language" className="input" value={language} onChange={(e) => setLanguage(e.target.value)}>
              {LANGUAGES.map((lang) => (
                <option key={lang.code} value={lang.code}>
                  {lang.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="upload-target">
              Translate transcript to
            </label>
            <select
              id="upload-target"
              className="input"
              value={targetLanguage}
              onChange={(e) => setTargetLanguage(e.target.value)}
            >
              <option value="">No translation</option>
              {TARGET_LANGUAGES.map((lang) => (
                <option key={lang} value={lang}>
                  {lang}
                </option>
              ))}
            </select>
          </div>
        </div>

        {folders.length > 0 && (
          <div>
            <label className="label" htmlFor="upload-folder">
              Folder
            </label>
            <select id="upload-folder" className="input" value={folderId} onChange={(e) => setFolderId(e.target.value)}>
              <option value="">No folder</option>
              {folders.map((folder) => (
                <option key={folder.id} value={folder.id}>
                  {folder.name}
                </option>
              ))}
            </select>
          </div>
        )}

        <div>
          <label className="label" htmlFor="upload-prompt">
            Keywords / speaker names (optional)
          </label>
          <input
            id="upload-prompt"
            className="input"
            value={initialPrompt}
            onChange={(e) => setInitialPrompt(e.target.value)}
            placeholder="e.g. VoxAI, Priya, Kubernetes, Q4 OKRs"
            maxLength={240}
          />
          <Vocabulary value={initialPrompt} onUse={setInitialPrompt} />
        </div>

        <p className="text-xs leading-relaxed text-muted">
          Only upload recordings you have permission to use. VoxAI keeps audio private to your account.
        </p>

        <div className="flex items-center justify-end gap-2 pt-1">
          <button type="button" className="btn btn-ghost" onClick={close} disabled={busy}>
            Cancel
          </button>
          <button type="button" className="btn btn-gold" onClick={submit} disabled={busy || !file}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <UploadCloud className="h-4 w-4" />}
            {busy ? "Uploading…" : "Upload and process"}
          </button>
        </div>
      </div>
    </Modal>
  );
}
