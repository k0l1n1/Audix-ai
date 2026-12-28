"use client";

import { useState } from "react";
import Link from "next/link";
import { Download, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { clearLiveBackup } from "@/lib/liveBackup";
import { Modal } from "./Modal";
import { Notice } from "./Notice";

export function AccountControls() {
  const { user, logout } = useAuth();
  const [confirming, setConfirming] = useState(false);
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!user) return null;
  const matches = email.trim().toLowerCase() === user.email.toLowerCase();

  function close() {
    if (busy) return;
    setEmail("");
    setError("");
    setConfirming(false);
  }

  async function run(action: "export" | "delete") {
    if (!user || busy || (action === "delete" && !matches)) return;
    setBusy(true);
    setError("");
    try {
      if (action === "export") {
        await api.exportAccount();
      } else {
        await api.deleteAccount();
        await clearLiveBackup(user.id).catch(() => undefined);
        logout();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-10 space-y-4 border-t border-line pt-6">
      <h2 className="section-title">Account and privacy</h2>
      <p className="text-sm leading-relaxed text-muted">
        Download your account data, transcripts, tasks and chat history as JSON.
        Audio files are separate. <Link href="/privacy" className="link underline">Privacy and consent</Link>
      </p>
      {error && !confirming && <Notice tone="error">{error}</Notice>}
      <div className="flex flex-wrap gap-3">
        <button className="btn btn-ghost" disabled={busy} onClick={() => void run("export")}>
          <Download className="h-4 w-4" /> {busy && !confirming ? "Preparing…" : "Download my data"}
        </button>
        <button className="btn btn-danger" disabled={busy} onClick={() => { setError(""); setConfirming(true); }}>
          <Trash2 className="h-4 w-4" /> Delete account
        </button>
      </div>
      <Modal open={confirming} onClose={close} title="Delete your account?"
        subtitle="This permanently deletes your recordings, transcripts, tasks and chats. You cannot undo this.">
        <label className="label break-all" htmlFor="confirm-email">Type {user.email} to confirm</label>
        <input className="input" id="confirm-email" type="email" autoComplete="off"
          value={email} disabled={busy} onChange={(e) => setEmail(e.target.value)} />
        {error && <Notice tone="error" className="mt-3">{error}</Notice>}
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <button className="btn btn-ghost" disabled={busy} onClick={close}>Cancel</button>
          <button className="btn btn-danger" disabled={busy || !matches} onClick={() => void run("delete")}>
            {busy ? "Deleting…" : "Permanently delete account"}
          </button>
        </div>
      </Modal>
    </section>
  );
}
