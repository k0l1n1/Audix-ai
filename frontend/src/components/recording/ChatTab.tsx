"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Bot, Clock, Eraser, Loader2, Send, Sparkles, UserRound } from "lucide-react";
import { Notice } from "@/components/Notice";
import { ApiError, api } from "@/lib/api";
import { formatDuration } from "@/lib/format";
import type { Citation } from "@/lib/types";
import { newLocalId, type TabProps } from "./shared";

type ChatItem = {
  id: string;
  role: string;
  content: string;
  citations: Citation[];
  created_at: string;
  used_llm?: boolean;
};

const SUGGESTIONS = [
  "What were the important decisions?",
  "What tasks were assigned?",
  "Summarise the conversation in five points.",
  "What problems were identified?",
  "When was the budget discussed?",
];

export function ChatTab({ rec, onSeek }: TabProps) {
  const [messages, setMessages] = useState<ChatItem[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [input, setInput] = useState("");
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [clearing, setClearing] = useState(false);
  const endRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const loadHistory = useCallback(async () => {
    setLoadingHistory(true);
    try {
      const history = await api.getChatHistory(rec.id);
      setMessages(history.map((m) => ({ ...m, citations: m.citations || [] })));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load the chat history.");
    } finally {
      setLoadingHistory(false);
    }
  }, [rec.id]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, asking]);

  const ask = async (question: string) => {
    const trimmed = question.trim();
    if (!trimmed || asking) return;
    setError(null);
    setAsking(true);
    setInput("");
    const tempId = newLocalId();
    setMessages((prev) => [
      ...prev,
      { id: tempId, role: "user", content: trimmed, citations: [], created_at: new Date().toISOString() },
    ]);
    try {
      const res = await api.ask(rec.id, trimmed);
      setMessages((prev) => [
        ...prev,
        {
          id: newLocalId(),
          role: "assistant",
          content: res.answer,
          citations: res.citations,
          created_at: new Date().toISOString(),
          used_llm: res.used_llm,
        },
      ]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The assistant could not answer. Try again.");
    } finally {
      setAsking(false);
      inputRef.current?.focus();
    }
  };

  const clear = async () => {
    setClearing(true);
    setError(null);
    try {
      await api.clearChat(rec.id);
      setMessages([]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not clear the chat.");
    } finally {
      setClearing(false);
    }
  };

  const noTranscript = rec.segments.length === 0;

  return (
    <div className="card flex min-h-[520px] flex-col overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-4">
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gold-soft text-gold-strong">
            <Sparkles className="h-4 w-4" />
          </span>
          <div>
            <h2 className="text-sm font-semibold text-ink">Ask this recording</h2>
            <p className="text-xs text-muted">Answers come from the transcript, with timestamps.</p>
          </div>
        </div>
        {messages.length > 0 && (
          <button type="button" className="btn btn-subtle btn-sm" onClick={() => void clear()} disabled={clearing}>
            {clearing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Eraser className="h-3.5 w-3.5" />}
            Clear chat
          </button>
        )}
      </div>

      {/* Messages */}
      <div className="scroll-slim flex-1 space-y-4 overflow-y-auto px-5 py-5" style={{ maxHeight: "56vh" }}>
        {loadingHistory ? (
          <div className="flex items-center gap-2 text-sm text-muted">
            <Loader2 className="h-4 w-4 animate-spin text-gold" />
            Loading conversation…
          </div>
        ) : messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center py-8 text-center">
            <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gold-soft text-gold-strong">
              <Bot className="h-5 w-5" />
            </span>
            <p className="mt-4 font-medium text-ink">Ask anything about this conversation</p>
            <p className="mt-1 max-w-sm text-sm text-muted">
              VoxAI retrieves the most relevant transcript segments and answers from them only. If something was not
              said, it will tell you.
            </p>
            {!noTranscript && (
              <div className="mt-5 flex max-w-lg flex-wrap justify-center gap-2">
                {SUGGESTIONS.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    className="chip cursor-pointer transition-colors hover:border-gold hover:text-gold-strong"
                    onClick={() => void ask(suggestion)}
                    disabled={asking}
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            )}
          </div>
        ) : (
          messages.map((message) => {
            const mine = message.role === "user";
            return (
              <div key={message.id} className={`flex gap-3 ${mine ? "justify-end" : ""}`}>
                {!mine && (
                  <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gold-soft text-gold-strong">
                    <Bot className="h-4 w-4" />
                  </span>
                )}
                <div className={`max-w-[85%] ${mine ? "order-first" : ""}`}>
                  <div
                    className={`rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                      mine
                        ? "rounded-br-md bg-ink text-white"
                        : "rounded-bl-md border border-line bg-paper text-ink"
                    }`}
                  >
                    <p className="whitespace-pre-wrap break-words">{message.content}</p>
                  </div>
                  {!mine && message.used_llm === false && (
                    <p className="mt-1.5 text-[0.7rem] text-faint">
                      AI model not configured — showing the closest transcript excerpts.
                    </p>
                  )}
                  {!mine && message.citations && message.citations.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {message.citations.slice(0, 6).map((citation, index) => (
                        <button
                          key={`${citation.segment_id}-${index}`}
                          type="button"
                          onClick={() => onSeek(citation.start_time)}
                          className="chip cursor-pointer transition-colors hover:border-gold hover:text-gold-strong"
                          title={citation.text}
                        >
                          <Clock className="h-3 w-3" />
                          {formatDuration(citation.start_time)}
                          {citation.speaker ? ` · ${citation.speaker}` : ""}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                {mine && (
                  <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-mist text-muted">
                    <UserRound className="h-4 w-4" />
                  </span>
                )}
              </div>
            );
          })
        )}
        {asking && (
          <div className="flex items-center gap-3">
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-gold-soft text-gold-strong">
              <Bot className="h-4 w-4" />
            </span>
            <div className="flex items-center gap-2 rounded-2xl rounded-bl-md border border-line bg-paper px-4 py-3 text-sm text-muted">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-gold" />
              Searching the transcript…
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      {/* Input */}
      <div className="border-t border-line bg-white px-4 py-3.5 sm:px-5">
        {error && <Notice tone="error" className="mb-3">{error}</Notice>}
        {noTranscript ? (
          <p className="text-sm text-muted">This recording has no transcript yet. Chat becomes available after processing.</p>
        ) : (
          <>
            <form
              className="flex items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                void ask(input);
              }}
            >
              <textarea
                ref={inputRef}
                className="input max-h-32 min-h-[44px] flex-1 resize-none"
                rows={1}
                placeholder="Ask about decisions, tasks, a speaker, a number…"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void ask(input);
                  }
                }}
                disabled={asking}
                aria-label="Question about this recording"
              />
              <button type="submit" className="btn btn-gold h-11 w-11 shrink-0 p-0" disabled={asking || !input.trim()} aria-label="Send question">
                {asking ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
              </button>
            </form>
            <p className="mt-2 text-[0.7rem] text-faint">
              The assistant uses this recording only. Click a citation timestamp to hear the exact moment.
            </p>
          </>
        )}
      </div>
    </div>
  );
}
