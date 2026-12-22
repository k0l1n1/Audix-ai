"use client";

import { useState } from "react";
import {
  CalendarClock,
  Check,
  CheckSquare,
  Clock,
  Loader2,
  Pencil,
  Plus,
  Trash2,
  UserRound,
  X,
} from "lucide-react";
import { Modal } from "@/components/Modal";
import { Notice } from "@/components/Notice";
import { ApiError, api } from "@/lib/api";
import { formatDuration } from "@/lib/format";
import type { ActionItem } from "@/lib/types";
import type { TabProps } from "./shared";

const PRIORITY_STYLES: Record<string, string> = {
  high: "border-[#f0d3cc] bg-[#fdf4f1] text-[#8c3324]",
  medium: "border-[#ecdfbd] bg-gold-soft text-gold-strong",
  low: "border-line bg-mist text-muted",
};

const STATUS_LABELS: Record<string, string> = {
  pending: "Pending",
  in_progress: "In progress",
  completed: "Completed",
};

type EditFields = {
  title: string;
  description: string;
  assigned_to: string;
  deadline: string;
  priority: string;
  status: string;
};

export function ActionsTab({ rec, refresh, onSeek }: TabProps) {
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [confirmId, setConfirmId] = useState<string | null>(null);

  const [addOpen, setAddOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newOwner, setNewOwner] = useState("");
  const [newDeadline, setNewDeadline] = useState("");
  const [newPriority, setNewPriority] = useState("medium");

  const [editing, setEditing] = useState<ActionItem | null>(null);
  const [edit, setEdit] = useState<EditFields>({ title: "", description: "", assigned_to: "", deadline: "", priority: "medium", status: "pending" });
  const [savingEdit, setSavingEdit] = useState(false);

  const items = [...rec.action_items].sort((a, b) => {
    const doneDiff = Number(a.status === "completed") - Number(b.status === "completed");
    return doneDiff !== 0 ? doneDiff : a.created_at.localeCompare(b.created_at);
  });
  const pending = items.filter((a) => a.status !== "completed").length;

  const toggle = async (item: ActionItem) => {
    setBusyId(item.id);
    setError(null);
    try {
      await api.updateActionItem(item.id, { status: item.status === "completed" ? "pending" : "completed" });
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update the task.");
    } finally {
      setBusyId(null);
    }
  };

  const remove = async (item: ActionItem) => {
    setBusyId(item.id);
    setError(null);
    try {
      await api.deleteActionItem(item.id);
      setConfirmId(null);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the task.");
    } finally {
      setBusyId(null);
    }
  };

  const create = async () => {
    if (!newTitle.trim()) return;
    setAdding(true);
    setError(null);
    try {
      await api.createActionItem(rec.id, {
        title: newTitle.trim(),
        description: newDescription.trim(),
        assigned_to: newOwner.trim() || null,
        deadline: newDeadline.trim() || null,
        priority: newPriority,
      });
      setNewTitle("");
      setNewDescription("");
      setNewOwner("");
      setNewDeadline("");
      setNewPriority("medium");
      setAddOpen(false);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add the task.");
    } finally {
      setAdding(false);
    }
  };

  const openEdit = (item: ActionItem) => {
    setEditing(item);
    setEdit({
      title: item.title,
      description: item.description,
      assigned_to: item.assigned_to || "",
      deadline: item.deadline || "",
      priority: item.priority,
      status: item.status,
    });
  };

  const saveEdit = async () => {
    if (!editing) return;
    if (!edit.title.trim()) {
      setError("The task title cannot be empty.");
      return;
    }
    setSavingEdit(true);
    setError(null);
    try {
      await api.updateActionItem(editing.id, {
        title: edit.title.trim(),
        description: edit.description.trim(),
        assigned_to: edit.assigned_to.trim() || null,
        deadline: edit.deadline.trim() || null,
        priority: edit.priority,
        status: edit.status,
      });
      setEditing(null);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the task.");
    } finally {
      setSavingEdit(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="section-title text-xl">Action items</h2>
          <p className="mt-1 text-sm text-muted">
            {items.length} task{items.length === 1 ? "" : "s"} · {pending} pending. Owners and deadlines appear only
            when they were said in the conversation.
          </p>
        </div>
        <button type="button" className="btn btn-primary shrink-0" onClick={() => setAddOpen((v) => !v)}>
          {addOpen ? <X className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
          {addOpen ? "Close" : "Add task"}
        </button>
      </div>

      {error && <Notice tone="error">{error}</Notice>}

      {addOpen && (
        <div className="card animate-rise space-y-4 p-5">
          <p className="text-sm font-medium text-ink">New action item</p>
          <div>
            <label className="label" htmlFor="task-title">Task title</label>
            <input id="task-title" className="input" value={newTitle} onChange={(e) => setNewTitle(e.target.value)} placeholder="e.g. Send the revised proposal" maxLength={300} />
          </div>
          <div>
            <label className="label" htmlFor="task-description">Description</label>
            <textarea id="task-description" className="input min-h-[70px]" value={newDescription} onChange={(e) => setNewDescription(e.target.value)} placeholder="Details, context, links…" />
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="label" htmlFor="task-owner">Assigned to</label>
              <input id="task-owner" className="input" value={newOwner} onChange={(e) => setNewOwner(e.target.value)} placeholder="Optional" maxLength={200} />
            </div>
            <div>
              <label className="label" htmlFor="task-deadline">Deadline</label>
              <input id="task-deadline" className="input" value={newDeadline} onChange={(e) => setNewDeadline(e.target.value)} placeholder="Optional, e.g. Friday" maxLength={120} />
            </div>
            <div>
              <label className="label" htmlFor="task-priority">Priority</label>
              <select id="task-priority" className="input" value={newPriority} onChange={(e) => setNewPriority(e.target.value)}>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn btn-ghost" onClick={() => setAddOpen(false)} disabled={adding}>
              Cancel
            </button>
            <button type="button" className="btn btn-gold" onClick={() => void create()} disabled={adding || !newTitle.trim()}>
              {adding ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
              Add task
            </button>
          </div>
        </div>
      )}

      {items.length === 0 ? (
        <div className="card flex flex-col items-center justify-center px-6 py-14 text-center">
          <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-mist text-muted">
            <CheckSquare className="h-5 w-5" />
          </span>
          <p className="mt-4 font-medium text-ink">No action items yet</p>
          <p className="mt-1 max-w-sm text-sm text-muted">
            {rec.status === "completed"
              ? "VoxAI found no tasks in this conversation, or AI analysis is not configured. Add a task manually if needed."
              : "Tasks appear here after processing finishes."}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => {
            const done = item.status === "completed";
            const busy = busyId === item.id;
            return (
              <article key={item.id} className={`card p-5 transition-colors ${done ? "bg-paper" : ""}`}>
                <div className="flex items-start gap-3.5">
                  <button
                    type="button"
                    onClick={() => void toggle(item)}
                    disabled={busy}
                    className={`mt-0.5 flex h-5 w-5 shrink-0 cursor-pointer items-center justify-center rounded-md border transition-colors ${
                      done ? "border-gold bg-gold text-white" : "border-[#cfcbbf] bg-white hover:border-gold"
                    }`}
                    aria-label={done ? `Mark ${item.title} as pending` : `Mark ${item.title} as completed`}
                    aria-pressed={done}
                  >
                    {busy ? <Loader2 className="h-3 w-3 animate-spin text-muted" /> : done ? <Check className="h-3.5 w-3.5" /> : null}
                  </button>

                  <div className="min-w-0 flex-1">
                    <h3 className={`text-[0.95rem] font-semibold leading-snug ${done ? "text-muted line-through" : "text-ink"}`}>
                      {item.title}
                    </h3>
                    {item.description && (
                      <p className="mt-1 text-sm leading-relaxed text-muted">{item.description}</p>
                    )}
                    <div className="mt-3 flex flex-wrap items-center gap-1.5">
                      <span className="chip">
                        <UserRound className="h-3 w-3" />
                        {item.assigned_to || "Owner not mentioned"}
                      </span>
                      <span className="chip">
                        <CalendarClock className="h-3 w-3" />
                        {item.deadline || "No deadline stated"}
                      </span>
                      <span className={`chip ${PRIORITY_STYLES[item.priority] || ""}`}>{item.priority} priority</span>
                      <span className="chip">{STATUS_LABELS[item.status] || item.status}</span>
                      {item.source_timestamp !== null && item.source_timestamp !== undefined && (
                        <button
                          type="button"
                          onClick={() => onSeek(item.source_timestamp as number)}
                          className="chip cursor-pointer transition-colors hover:border-gold hover:text-gold-strong"
                          title="Play the moment this task was mentioned"
                        >
                          <Clock className="h-3 w-3" />
                          {formatDuration(item.source_timestamp)}
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-0.5">
                    {confirmId === item.id ? (
                      <span className="flex items-center gap-1.5">
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => void remove(item)} disabled={busy}>
                          Delete
                        </button>
                        <button type="button" className="btn btn-subtle btn-sm" onClick={() => setConfirmId(null)} disabled={busy}>
                          Cancel
                        </button>
                      </span>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="btn btn-subtle btn-sm btn-icon"
                          onClick={() => openEdit(item)}
                          aria-label={`Edit ${item.title}`}
                          title="Edit task"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          className="btn btn-subtle btn-sm btn-icon hover:text-danger"
                          onClick={() => setConfirmId(item.id)}
                          aria-label={`Delete ${item.title}`}
                          title="Delete task"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Edit modal */}
      <Modal open={Boolean(editing)} onClose={() => setEditing(null)} title="Edit action item" subtitle="Keep tasks accurate and up to date.">
        <div className="space-y-4">
          <div>
            <label className="label" htmlFor="edit-title">Task title</label>
            <input id="edit-title" className="input" value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} maxLength={300} />
          </div>
          <div>
            <label className="label" htmlFor="edit-description">Description</label>
            <textarea id="edit-description" className="input min-h-[80px]" value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor="edit-owner">Assigned to</label>
              <input id="edit-owner" className="input" value={edit.assigned_to} onChange={(e) => setEdit({ ...edit, assigned_to: e.target.value })} placeholder="Leave empty if unknown" maxLength={200} />
            </div>
            <div>
              <label className="label" htmlFor="edit-deadline">Deadline</label>
              <input id="edit-deadline" className="input" value={edit.deadline} onChange={(e) => setEdit({ ...edit, deadline: e.target.value })} placeholder="Leave empty if unknown" maxLength={120} />
            </div>
            <div>
              <label className="label" htmlFor="edit-priority">Priority</label>
              <select id="edit-priority" className="input" value={edit.priority} onChange={(e) => setEdit({ ...edit, priority: e.target.value })}>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
            </div>
            <div>
              <label className="label" htmlFor="edit-status">Status</label>
              <select id="edit-status" className="input" value={edit.status} onChange={(e) => setEdit({ ...edit, status: e.target.value })}>
                <option value="pending">Pending</option>
                <option value="in_progress">In progress</option>
                <option value="completed">Completed</option>
              </select>
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn btn-ghost" onClick={() => setEditing(null)} disabled={savingEdit}>
              Cancel
            </button>
            <button type="button" className="btn btn-gold" onClick={() => void saveEdit()} disabled={savingEdit}>
              {savingEdit && <Loader2 className="h-4 w-4 animate-spin" />}
              Save changes
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
