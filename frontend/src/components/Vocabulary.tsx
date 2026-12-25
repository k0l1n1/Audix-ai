"use client";

import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";

export function Vocabulary({ value, onUse }: { value: string; onUse: (text: string) => void }) {
  const { user } = useAuth();
  const key = user ? `audix:vocabulary:${user.id}` : "";
  const [saved, setSaved] = useState("");
  const [error, setError] = useState(false);

  useEffect(() => {
    try {
      setSaved(key ? localStorage.getItem(key) || "" : "");
    } catch {
      setError(true);
    }
  }, [key]);

  function save(text: string) {
    try {
      if (text) localStorage.setItem(key, text);
      else localStorage.removeItem(key);
      setSaved(text);
    } catch {
      setError(true);
    }
  }

  if (!key) return null;
  if (error) return <p className="mt-1 text-xs text-muted">Browser storage unavailable. Keywords still apply to this recording.</p>;
  return (
    <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted">
      <button type="button" className="underline disabled:no-underline disabled:opacity-60"
        disabled={!value.trim() || value.trim() === saved} onClick={() => save(value.trim())}>
        {saved && value.trim() === saved ? "Saved on this browser" : saved ? "Replace saved keywords" : "Save on this browser"}
      </button>
      {saved && saved !== value && (
        <button type="button" className="underline" onClick={() => onUse(saved)}>Use saved keywords</button>
      )}
      {saved && <button type="button" className="underline" onClick={() => save("")}>Forget saved keywords</button>}
    </div>
  );
}
