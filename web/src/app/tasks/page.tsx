"use client";

import { useCallback, useEffect, useState } from "react";

type Task = {
  id: number;
  title: string;
  status: string;
  priority: string;
  deadline: string | null;
  project: string | null;
  description: string | null;
};

const COLUMNS = [
  { key: "todo", label: "Chưa làm" },
  { key: "doing", label: "Đang làm" },
  { key: "done", label: "Xong" },
] as const;

const PRIO_COLOR: Record<string, string> = {
  high: "bg-red-500/20 text-red-300 border-red-500/40",
  med: "bg-yellow-500/20 text-yellow-300 border-yellow-500/40",
  low: "bg-zinc-500/20 text-muted border-zinc-500/40",
};

function fmtDeadline(iso: string | null) {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    return d.toLocaleString("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function isOverdue(iso: string | null, status: string): boolean {
  if (!iso || status === "done") return false;
  try {
    return new Date(iso).getTime() < Date.now();
  } catch {
    return false;
  }
}

export default function TasksPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch("/api/tasks?limit=200");
      const data = await res.json();
      setTasks(data.tasks || []);
      setError(null);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function updateStatus(id: number, status: string) {
    setBusy(id);
    try {
      const res = await fetch(`/api/tasks/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });
      if (res.ok) {
        const d = await res.json();
        setTasks((ts) => ts.map((t) => (t.id === id ? { ...t, ...d.task } : t)));
      }
    } finally {
      setBusy(null);
    }
  }

  async function deleteTask(id: number) {
    if (!confirm(`Xoá task #${id}?`)) return;
    setBusy(id);
    try {
      const res = await fetch(`/api/tasks/${id}`, { method: "DELETE" });
      if (res.ok) setTasks((ts) => ts.filter((t) => t.id !== id));
    } finally {
      setBusy(null);
    }
  }

  const byStatus: Record<string, Task[]> = { todo: [], doing: [], done: [] };
  for (const t of tasks) {
    (byStatus[t.status] ?? byStatus.todo).push(t);
  }

  return (
    <div className="max-w-6xl w-full mx-auto px-4 py-4 flex-1">
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-lg font-semibold">Tasks</h1>
        <button
          onClick={load}
          className="text-sm text-muted hover:text-text transition"
        >
          Reload
        </button>
      </div>

      {loading && <div className="text-muted text-sm">Đang tải...</div>}
      {error && <div className="text-red-400 text-sm">Lỗi: {error}</div>}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {COLUMNS.map((col) => (
          <section
            key={col.key}
            className="bg-panel/50 border border-border rounded-lg p-3 min-h-[200px]"
          >
            <h2 className="text-sm text-muted mb-3 flex items-center justify-between">
              <span>{col.label}</span>
              <span className="text-xs">{byStatus[col.key].length}</span>
            </h2>

            <div className="space-y-2">
              {byStatus[col.key].length === 0 && (
                <div className="text-muted text-xs italic">Trống</div>
              )}

              {byStatus[col.key].map((t) => {
                const overdue = isOverdue(t.deadline, t.status);
                return (
                  <div
                    key={t.id}
                    className={
                      "bg-bg border rounded-md px-3 py-2 transition " +
                      (busy === t.id ? "opacity-50 " : "") +
                      (overdue ? "border-red-500/60" : "border-border hover:border-accent")
                    }
                  >
                    <div className="flex items-start gap-2 mb-1">
                      <span className="text-muted text-xs shrink-0">#{t.id}</span>
                      <span
                        className={
                          "text-[10px] font-mono px-1.5 py-0.5 rounded border shrink-0 " +
                          (PRIO_COLOR[t.priority] || PRIO_COLOR.low)
                        }
                      >
                        {t.priority.toUpperCase()}
                      </span>
                      <span className="flex-1 text-sm">{t.title}</span>
                    </div>

                    {t.deadline && (
                      <div className={"text-xs mb-1 " + (overdue ? "text-red-400" : "text-muted")}>
                        Hạn {fmtDeadline(t.deadline)}
                        {overdue && " — QUÁ HẠN"}
                      </div>
                    )}

                    {t.project && (
                      <div className="text-xs text-muted mb-2">[{t.project}]</div>
                    )}

                    <div className="flex flex-wrap gap-1 mt-2">
                      {COLUMNS.filter((c) => c.key !== col.key).map((target) => (
                        <button
                          key={target.key}
                          onClick={() => updateStatus(t.id, target.key)}
                          disabled={busy === t.id}
                          className="text-xs text-muted hover:text-text border border-border hover:border-accent rounded px-2 py-0.5 transition"
                        >
                          → {target.label}
                        </button>
                      ))}
                      <button
                        onClick={() => deleteTask(t.id)}
                        disabled={busy === t.id}
                        className="text-xs text-red-400 hover:text-red-300 border border-red-500/30 hover:border-red-500/60 rounded px-2 py-0.5 transition ml-auto"
                      >
                        Xoá
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}
